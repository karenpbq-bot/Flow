from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from models import db, MypeEmpresa, MypeTercero, MypeCategoria, MypeIngreso, MypeGasto, MypeComprobante

finanzas_bp = Blueprint('finanzas', __name__)

TIPO_DOC_SUNAT_MAP = {
    '01': 'Factura',
    '03': 'Boleta',
    '07': 'Nota de Crédito',
    '08': 'Nota de Débito',
    '02': 'Recibo por Honorarios',
}


def _rango_periodo(periodo_str):
    try:
        anio, mes = map(int, periodo_str.split('-'))
    except Exception:
        hoy = datetime.now()
        anio, mes = hoy.year, hoy.month
    inicio = datetime(anio, mes, 1).date()
    if mes == 12:
        fin = datetime(anio + 1, 1, 1).date()
    else:
        fin = datetime(anio, mes + 1, 1).date()
    return f"{anio:04d}-{mes:02d}", inicio, fin


def _decimal_seguro(valor, default='0.00'):
    try:
        limpio = str(valor).strip().replace(',', '.')
        return Decimal(limpio) if limpio else Decimal(default)
    except (InvalidOperation, ValueError):
        return Decimal(default)


def _fecha_segura(valor_str):
    if not valor_str:
        return date.today()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d'):
        try:
            return datetime.strptime(valor_str.strip(), fmt).date()
        except ValueError:
            continue
    return date.today()


def _parsear_qr_sunat(qr_texto):
    """
    Estructura estándar QR comprobante electrónico Perú (SUNAT):
    RUC_EMISOR | TIPO_DOC | SERIE | NUMERO | IGV | TOTAL | FECHA_EMISION | TIPO_DOC_ADQ | NUM_DOC_ADQ | HASH
    """
    partes = [p.strip() for p in (qr_texto or '').split('|')]
    if len(partes) < 7:
        return None

    ruc_emisor = partes[0]
    cod_tipo = partes[1]
    serie = partes[2]
    numero = partes[3]
    igv = _decimal_seguro(partes[4])
    total = _decimal_seguro(partes[5])
    fecha_emision = _fecha_segura(partes[6])

    base_imponible = max(Decimal('0.00'), (total - igv).quantize(Decimal('0.01')))
    tipo_comprobante = TIPO_DOC_SUNAT_MAP.get(cod_tipo, 'Factura')
    serie_numero = f"{serie}-{numero}" if serie and numero else (serie or numero)

    return {
        'ruc_emisor': ruc_emisor,
        'tipo_comprobante': tipo_comprobante,
        'serie_numero': serie_numero,
        'monto_igv': f"{igv:.2f}",
        'base_imponible': f"{base_imponible:.2f}",
        'total_gasto': f"{total:.2f}",
        'fecha_emision': fecha_emision.strftime('%Y-%m-%d'),
        'igv_credito_fiscal': 'Crédito fiscal' if igv > 0 else 'Sin IGV / No aplica',
    }


def _obtener_o_crear_empresa():
    empresa = MypeEmpresa.query.first()
    if not empresa:
        empresa = MypeEmpresa(
            ruc='20000000001',
            razon_social='Mi Empresa MYPE S.A.C.',
            nombre_comercial='Flow MYPE',
            regimen_tributario='MYPE Tributario',
            moneda_base='PEN'
        )
        db.session.add(empresa)
        db.session.commit()
    return empresa


def _obtener_o_crear_proveedor(id_empresa, ruc_doc, razon_social):
    ruc_limpio = (ruc_doc or '').strip()
    nombre_limpio = (razon_social or '').strip()
    if not ruc_limpio and not nombre_limpio:
        return None

    tercero = None
    if ruc_limpio:
        tercero = MypeTercero.query.filter_by(
            id_empresa=id_empresa,
            numero_doc=ruc_limpio
        ).first()

    if not tercero:
        tipo_doc = '6' if len(ruc_limpio) == 11 else ('1' if len(ruc_limpio) == 8 else '0')
        tercero = MypeTercero(
            id_empresa=id_empresa,
            tipo_tercero='PROVEEDOR',
            tipo_doc=tipo_doc,
            numero_doc=ruc_limpio,
            razon_social=nombre_limpio or f"Proveedor {ruc_limpio}",
        )
        db.session.add(tercero)
        db.session.flush()
    elif nombre_limpio and tercero.razon_social.startswith('Proveedor '):
        tercero.razon_social = nombre_limpio

    return tercero


@finanzas_bp.route('/')
@finanzas_bp.route('/resumen')
def resumen():
    empresa = _obtener_o_crear_empresa()
    periodo_str = request.args.get('periodo') or datetime.now().strftime('%Y-%m')
    periodo_norm, f_inicio, f_fin = _rango_periodo(periodo_str)

    ingresos_mes = MypeIngreso.query.filter(
        MypeIngreso.id_empresa == empresa.id_empresa,
        MypeIngreso.fecha_emision >= f_inicio,
        MypeIngreso.fecha_emision < f_fin,
        MypeIngreso.estado_cobro != 'Anulado'
    ).all()

    gastos_mes = MypeGasto.query.filter(
        MypeGasto.id_empresa == empresa.id_empresa,
        MypeGasto.fecha_emision >= f_inicio,
        MypeGasto.fecha_emision < f_fin,
        MypeGasto.estado_pago != 'Anulado'
    ).all()

    total_ingresos = sum((i.total_ingreso or Decimal('0.00')) for i in ingresos_mes)
    total_gastos = sum((g.total_gasto or Decimal('0.00')) for g in gastos_mes)
    igv_ventas = sum((i.monto_igv or Decimal('0.00')) for i in ingresos_mes)
    igv_compras = sum(
        (g.monto_igv or Decimal('0.00'))
        for g in gastos_mes
        if g.igv_credito_fiscal == 'Crédito fiscal'
    )
    por_cobrar = sum(
        (i.total_ingreso or Decimal('0.00'))
        for i in ingresos_mes
        if i.estado_cobro in ['Pendiente', 'Parcial']
    )
    por_pagar = sum(
        (g.total_gasto or Decimal('0.00'))
        for g in gastos_mes
        if g.estado_pago in ['Pendiente', 'Parcial']
    )

    kpis = {
        'total_ingresos': total_ingresos,
        'total_gastos': total_gastos,
        'resultado_neto': total_ingresos - total_gastos,
        'igv_estimado': igv_ventas - igv_compras,
        'por_cobrar': por_cobrar,
        'por_pagar': por_pagar,
        'cant_ingresos': len(ingresos_mes),
        'cant_gastos': len(gastos_mes),
    }

    return render_template(
        'resumen.html',
        empresa=empresa,
        periodo_actual=periodo_norm,
        kpis=kpis,
        ingresos_recientes=ingresos_mes[:5],
        gastos_recientes=gastos_mes[:5]
    )


@finanzas_bp.route('/api/parse-qr', methods=['POST'])
def api_parse_qr():
    data = request.get_json(silent=True) or {}
    qr_texto = data.get('qr_texto', '')
    resultado = _parsear_qr_sunat(qr_texto)
    if not resultado:
        return jsonify({
            'ok': False,
            'error': 'El código QR no corresponde a un comprobante electrónico SUNAT válido.'
        }), 400
    return jsonify({'ok': True, 'datos': resultado})


@finanzas_bp.route('/gastos', methods=['GET', 'POST'])
def gastos():
    empresa = _obtener_o_crear_empresa()
    periodo_str = request.args.get('periodo') or datetime.now().strftime('%Y-%m')
    periodo_norm, f_inicio, f_fin = _rango_periodo(periodo_str)

    if request.method == 'POST':
        try:
            ruc_prov = request.form.get('ruc_proveedor', '').strip()
            nombre_prov = request.form.get('razon_social_proveedor', '').strip()
            tercero = _obtener_o_crear_proveedor(empresa.id_empresa, ruc_prov, nombre_prov)

            fecha_emision = _fecha_segura(request.form.get('fecha_emision'))
            estado_pago = request.form.get('estado_pago', 'Pagado')
            fecha_pago = _fecha_segura(request.form.get('fecha_pago')) if estado_pago == 'Pagado' else None

            base_imp = _decimal_seguro(request.form.get('base_imponible'))
            monto_igv = _decimal_seguro(request.form.get('monto_igv'))
            total_gasto = _decimal_seguro(request.form.get('total_gasto'))

            if total_gasto == 0 and (base_imp > 0 or monto_igv > 0):
                total_gasto = base_imp + monto_igv

            id_cat_raw = request.form.get('id_categoria')
            id_categoria = int(id_cat_raw) if id_cat_raw and id_cat_raw.isdigit() else None

            nuevo_gasto = MypeGasto(
                id_empresa=empresa.id_empresa,
                id_tercero=tercero.id_tercero if tercero else None,
                id_categoria=id_categoria,
                fecha_emision=fecha_emision,
                fecha_pago=fecha_pago,
                estado_pago=estado_pago,
                tipo_comprobante=request.form.get('tipo_comprobante', 'Factura'),
                serie_numero=request.form.get('serie_numero', '').strip().upper(),
                clasificacion_niif=request.form.get('clasificacion_niif', 'Gasto Administrativo'),
                condicion_tributaria=request.form.get('condicion_tributaria', 'Deducible con sustento'),
                moneda=request.form.get('moneda', 'PEN'),
                tipo_cambio=_decimal_seguro(request.form.get('tipo_cambio'), '1.0000'),
                base_imponible=base_imp,
                igv_credito_fiscal=request.form.get('igv_credito_fiscal', 'Crédito fiscal'),
                monto_igv=monto_igv,
                total_gasto=total_gasto,
                medio_pago=request.form.get('medio_pago', 'Transferencia'),
                centro_costo=request.form.get('centro_costo', '').strip(),
                origen_registro=request.form.get('origen_registro', 'Manual'),
                qr_raw=request.form.get('qr_raw', '').strip(),
                observaciones=request.form.get('observaciones', '').strip(),
            )
            db.session.add(nuevo_gasto)
            db.session.commit()
            flash('Gasto registrado correctamente.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error al registrar el gasto: {str(e)}', 'danger')

        return redirect(url_for('finanzas.gastos', periodo=periodo_norm))

    lista_gastos = MypeGasto.query.filter(
        MypeGasto.id_empresa == empresa.id_empresa,
        MypeGasto.fecha_emision >= f_inicio,
        MypeGasto.fecha_emision < f_fin
    ).order_by(MypeGasto.fecha_emision.desc(), MypeGasto.id_gasto.desc()).all()

    categorias = MypeCategoria.query.filter_by(
        id_empresa=empresa.id_empresa,
        tipo_movimiento='GASTO',
        activo=True
    ).order_by(MypeCategoria.nombre.asc()).all()

    proveedores = MypeTercero.query.filter_by(
        id_empresa=empresa.id_empresa,
        activo=True
    ).order_by(MypeTercero.razon_social.asc()).all()

    total_periodo = sum((g.total_gasto or Decimal('0.00')) for g in lista_gastos if g.estado_pago != 'Anulado')
    igv_credito_periodo = sum(
        (g.monto_igv or Decimal('0.00'))
        for g in lista_gastos
        if g.estado_pago != 'Anulado' and g.igv_credito_fiscal == 'Crédito fiscal'
    )

    return render_template(
        'gastos.html',
        empresa=empresa,
        periodo_actual=periodo_norm,
        gastos=lista_gastos,
        categorias=categorias,
        proveedores=proveedores,
        total_periodo=total_periodo,
        igv_credito_periodo=igv_credito_periodo,
        hoy_str=date.today().strftime('%Y-%m-%d')
    )


@finanzas_bp.route('/gastos/<int:id_gasto>/eliminar', methods=['POST'])
def eliminar_gasto(id_gasto):
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    gasto = MypeGasto.query.get_or_404(id_gasto)
    try:
        db.session.delete(gasto)
        db.session.commit()
        flash('Gasto eliminado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'No se pudo eliminar: {str(e)}', 'danger')
    return redirect(url_for('finanzas.gastos', periodo=periodo_norm))


def _siguiente_correlativo(id_empresa, serie):
    ultimo = (
        MypeComprobante.query.filter_by(id_empresa=id_empresa, serie=serie)
        .order_by(MypeComprobante.correlativo.desc())
        .first()
    )
    return (ultimo.correlativo + 1) if ultimo else 1


@finanzas_bp.route('/emitir', methods=['GET', 'POST'])
def emitir():
    empresa = _obtener_o_crear_empresa()
    periodo_str = request.args.get('periodo') or datetime.now().strftime('%Y-%m')
    periodo_norm, f_inicio, f_fin = _rango_periodo(periodo_str)

    series_map = {
        'Factura': empresa.serie_factura or 'F001',
        'Boleta': empresa.serie_boleta or 'B001',
        'Nota de Crédito Factura': empresa.serie_nc_factura or 'FC01',
        'Nota de Crédito Boleta': empresa.serie_nc_boleta or 'BC01',
    }
    correlativos_siguientes = {
        tipo: _siguiente_correlativo(empresa.id_empresa, serie)
        for tipo, serie in series_map.items()
    }

    if request.method == 'POST':
        try:
            tipo_comp = request.form.get('tipo_comprobante', 'Factura')
            serie = request.form.get('serie', '').strip().upper() or series_map.get(tipo_comp, 'F001')
            correlativo = _siguiente_correlativo(empresa.id_empresa, serie)

            ruc_cli = request.form.get('ruc_cliente', '').strip()
            nombre_cli = request.form.get('razon_social_cliente', '').strip()

            if tipo_comp == 'Factura' and len(ruc_cli) != 11:
                flash('Para emitir una Factura electrónica es obligatorio ingresar un RUC válido de 11 dígitos.', 'warning')
                return redirect(url_for('finanzas.emitir', periodo=periodo_norm))

            tercero = _obtener_o_crear_cliente(empresa.id_empresa, ruc_cli, nombre_cli)
            fecha_emision = _fecha_segura(request.form.get('fecha_emision'))
            moneda = request.form.get('moneda', 'PEN')
            tipo_cambio = _decimal_seguro(request.form.get('tipo_cambio'), '1.0000')

            afectacion = request.form.get('afectacion_igv', 'gravado')
            op_gravadas = _decimal_seguro(request.form.get('op_gravadas'))
            op_exoneradas = _decimal_seguro(request.form.get('op_exoneradas'))
            op_inafectas = _decimal_seguro(request.form.get('op_inafectas'))
            monto_igv = _decimal_seguro(request.form.get('monto_igv'))
            importe_total = _decimal_seguro(request.form.get('importe_total'))

            if afectacion == 'gravado' and op_gravadas == 0 and importe_total > 0:
                op_gravadas = (importe_total / Decimal('1.18')).quantize(Decimal('0.01'))
                monto_igv = (importe_total - op_gravadas).quantize(Decimal('0.01'))
            elif afectacion == 'exonerado' and op_exoneradas == 0 and importe_total > 0:
                op_exoneradas = importe_total
                monto_igv = Decimal('0.00')

            estado_sunat = 'Aceptado (Beta)' if (empresa.sunat_modo or 'BETA') == 'BETA' else 'Pendiente envío'
            observaciones = request.form.get('observaciones', '').strip()

            nuevo_comp = MypeComprobante(
                id_empresa=empresa.id_empresa,
                id_tercero=tercero.id_tercero if tercero else None,
                tipo_comprobante=tipo_comp,
                serie=serie,
                correlativo=correlativo,
                fecha_emision=fecha_emision,
                moneda=moneda,
                tipo_cambio=tipo_cambio,
                op_gravadas=op_gravadas,
                op_exoneradas=op_exoneradas,
                op_inafectas=op_inafectas,
                monto_igv=monto_igv,
                importe_total=importe_total,
                estado_sunat=estado_sunat,
                observaciones=observaciones,
            )
            db.session.add(nuevo_comp)
            db.session.flush()

            # Sincronización automática con el libro de Ingresos
            estado_cobro = request.form.get('estado_cobro', 'Pendiente')
            medio_cobro = request.form.get('medio_cobro', 'Transferencia')
            serie_numero_str = f"{serie}-{correlativo:06d}"

            signo = Decimal('-1.00') if 'Nota de Crédito' in tipo_comp else Decimal('1.00')
            base_ingreso = (op_gravadas + op_exoneradas + op_inafectas) * signo

            ingreso_vinculado = MypeIngreso(
                id_empresa=empresa.id_empresa,
                id_tercero=tercero.id_tercero if tercero else None,
                id_comprobante=nuevo_comp.id_comprobante,
                fecha_emision=fecha_emision,
                fecha_cobro=fecha_emision if estado_cobro == 'Cobrado' else None,
                estado_cobro=estado_cobro,
                tipo_comprobante=tipo_comp,
                serie_numero=serie_numero_str,
                clasificacion_niif='Ingresos Actividades Ordinarias',
                moneda=moneda,
                tipo_cambio=tipo_cambio,
                base_imponible=base_ingreso,
                monto_igv=monto_igv * signo,
                total_ingreso=importe_total * signo,
                medio_cobro=medio_cobro,
                observaciones=observaciones,
            )
            db.session.add(ingreso_vinculado)
            db.session.commit()

            flash(f'Comprobante {serie_numero_str} emitido y registrado automáticamente en Ingresos.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error al emitir comprobante: {str(e)}', 'danger')

        return redirect(url_for('finanzas.emitir', periodo=periodo_norm))

    comprobantes = MypeComprobante.query.filter(
        MypeComprobante.id_empresa == empresa.id_empresa,
        MypeComprobante.fecha_emision >= f_inicio,
        MypeComprobante.fecha_emision < f_fin
    ).order_by(MypeComprobante.fecha_emision.desc(), MypeComprobante.id_comprobante.desc()).all()

    clientes = MypeTercero.query.filter_by(
        id_empresa=empresa.id_empresa,
        activo=True
    ).order_by(MypeTercero.razon_social.asc()).all()

    return render_template(
        'emitir.html',
        empresa=empresa,
        periodo_actual=periodo_norm,
        comprobantes=comprobantes,
        clientes=clientes,
        series_map=series_map,
        correlativos_siguientes=correlativos_siguientes,
        hoy_str=date.today().strftime('%Y-%m-%d')
    )


@finanzas_bp.route('/emitir/<int:id_comprobante>/anular', methods=['POST'])
def anular_comprobante(id_comprobante):
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    comp = MypeComprobante.query.get_or_404(id_comprobante)
    try:
        comp.estado_sunat = 'Anulado'
        ingreso_rel = MypeIngreso.query.filter_by(id_comprobante=comp.id_comprobante).first()
        if ingreso_rel:
            ingreso_rel.estado_cobro = 'Anulado'
        db.session.commit()
        flash(f'Comprobante {comp.serie}-{comp.correlativo:06d} anulado en SUNAT e Ingresos.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al anular comprobante: {str(e)}', 'danger')
    return redirect(url_for('finanzas.emitir', periodo=periodo_norm))


def _obtener_o_crear_cliente(id_empresa, ruc_doc, razon_social):
    ruc_limpio = (ruc_doc or '').strip()
    nombre_limpio = (razon_social or '').strip()
    if not ruc_limpio and not nombre_limpio:
        return None

    tercero = None
    if ruc_limpio:
        tercero = MypeTercero.query.filter_by(
            id_empresa=id_empresa,
            numero_doc=ruc_limpio
        ).first()

    if not tercero:
        tipo_doc = '6' if len(ruc_limpio) == 11 else ('1' if len(ruc_limpio) == 8 else '0')
        tercero = MypeTercero(
            id_empresa=id_empresa,
            tipo_tercero='CLIENTE',
            tipo_doc=tipo_doc,
            numero_doc=ruc_limpio,
            razon_social=nombre_limpio or f"Cliente {ruc_limpio}",
        )
        db.session.add(tercero)
        db.session.flush()
    elif nombre_limpio and tercero.razon_social.startswith('Cliente '):
        tercero.razon_social = nombre_limpio

    return tercero


@finanzas_bp.route('/ingresos', methods=['GET', 'POST'])
def ingresos():
    empresa = _obtener_o_crear_empresa()
    periodo_str = request.args.get('periodo') or datetime.now().strftime('%Y-%m')
    periodo_norm, f_inicio, f_fin = _rango_periodo(periodo_str)

    if request.method == 'POST':
        try:
            ruc_cli = request.form.get('ruc_cliente', '').strip()
            nombre_cli = request.form.get('razon_social_cliente', '').strip()
            tercero = _obtener_o_crear_cliente(empresa.id_empresa, ruc_cli, nombre_cli)

            fecha_emision = _fecha_segura(request.form.get('fecha_emision'))
            estado_cobro = request.form.get('estado_cobro', 'Cobrado')
            fecha_cobro = _fecha_segura(request.form.get('fecha_cobro')) if estado_cobro == 'Cobrado' else None

            base_imp = _decimal_seguro(request.form.get('base_imponible'))
            monto_igv = _decimal_seguro(request.form.get('monto_igv'))
            total_ingreso = _decimal_seguro(request.form.get('total_ingreso'))

            if total_ingreso == 0 and (base_imp > 0 or monto_igv > 0):
                total_ingreso = base_imp + monto_igv

            id_cat_raw = request.form.get('id_categoria')
            id_categoria = int(id_cat_raw) if id_cat_raw and id_cat_raw.isdigit() else None

            nuevo_ingreso = MypeIngreso(
                id_empresa=empresa.id_empresa,
                id_tercero=tercero.id_tercero if tercero else None,
                id_categoria=id_categoria,
                fecha_emision=fecha_emision,
                fecha_cobro=fecha_cobro,
                estado_cobro=estado_cobro,
                tipo_comprobante=request.form.get('tipo_comprobante', 'Factura'),
                serie_numero=request.form.get('serie_numero', '').strip().upper(),
                clasificacion_niif=request.form.get('clasificacion_niif', 'Ingresos Actividades Ordinarias'),
                moneda=request.form.get('moneda', 'PEN'),
                tipo_cambio=_decimal_seguro(request.form.get('tipo_cambio'), '1.0000'),
                base_imponible=base_imp,
                monto_igv=monto_igv,
                total_ingreso=total_ingreso,
                medio_cobro=request.form.get('medio_cobro', 'Transferencia'),
                observaciones=request.form.get('observaciones', '').strip(),
            )
            db.session.add(nuevo_ingreso)
            db.session.commit()
            flash('Ingreso registrado correctamente.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error al registrar el ingreso: {str(e)}', 'danger')

        return redirect(url_for('finanzas.ingresos', periodo=periodo_norm))

    lista_ingresos = MypeIngreso.query.filter(
        MypeIngreso.id_empresa == empresa.id_empresa,
        MypeIngreso.fecha_emision >= f_inicio,
        MypeIngreso.fecha_emision < f_fin
    ).order_by(MypeIngreso.fecha_emision.desc(), MypeIngreso.id_ingreso.desc()).all()

    clientes = MypeTercero.query.filter_by(
        id_empresa=empresa.id_empresa,
        activo=True
    ).order_by(MypeTercero.razon_social.asc()).all()

    total_periodo = sum((i.total_ingreso or Decimal('0.00')) for i in lista_ingresos if i.estado_cobro != 'Anulado')
    por_cobrar_periodo = sum(
        (i.total_ingreso or Decimal('0.00'))
        for i in lista_ingresos
        if i.estado_cobro in ['Pendiente', 'Parcial']
    )

    return render_template(
        'ingresos.html',
        empresa=empresa,
        periodo_actual=periodo_norm,
        ingresos=lista_ingresos,
        clientes=clientes,
        total_periodo=total_periodo,
        por_cobrar_periodo=por_cobrar_periodo,
        hoy_str=date.today().strftime('%Y-%m-%d')
    )


@finanzas_bp.route('/ingresos/<int:id_ingreso>/cobrar', methods=['POST'])
def marcar_ingreso_cobrado(id_ingreso):
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    ingreso = MypeIngreso.query.get_or_404(id_ingreso)
    try:
        ingreso.estado_cobro = 'Cobrado'
        ingreso.fecha_cobro = date.today()
        db.session.commit()
        flash('Ingreso marcado como cobrado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al actualizar estado: {str(e)}', 'danger')
    return redirect(url_for('finanzas.ingresos', periodo=periodo_norm))


@finanzas_bp.route('/ingresos/<int:id_ingreso>/eliminar', methods=['POST'])
def eliminar_ingreso(id_ingreso):
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    ingreso = MypeIngreso.query.get_or_404(id_ingreso)
    try:
        db.session.delete(ingreso)
        db.session.commit()
        flash('Ingreso eliminado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'No se pudo eliminar: {str(e)}', 'danger')
    return redirect(url_for('finanzas.ingresos', periodo=periodo_norm))


@finanzas_bp.route('/catalogos', methods=['GET', 'POST'])
def catalogos():
    empresa = _obtener_o_crear_empresa()
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))

    if request.method == 'POST':
        accion = request.form.get('accion', '')
        try:
            if accion == 'nuevo_tercero':
                tipo_doc = request.form.get('tipo_doc', '6').strip()
                numero_doc = request.form.get('numero_doc', '').strip()
                razon_social = request.form.get('razon_social', '').strip()

                if not razon_social:
                    flash('La razón social o nombre del tercero es obligatorio.', 'warning')
                    return redirect(url_for('finanzas.catalogos', periodo=periodo_norm))

                nuevo_t = MypeTercero(
                    id_empresa=empresa.id_empresa,
                    tipo_tercero=request.form.get('tipo_tercero', 'CLIENTE'),
                    tipo_doc=tipo_doc,
                    numero_doc=numero_doc,
                    razon_social=razon_social,
                    direccion=request.form.get('direccion', '').strip(),
                    correo=request.form.get('correo', '').strip(),
                    telefono=request.form.get('telefono', '').strip(),
                    activo=True,
                )
                db.session.add(nuevo_t)
                db.session.commit()
                flash('Cliente/Proveedor registrado correctamente.', 'success')

            elif accion == 'nueva_categoria':
                nombre_cat = request.form.get('nombre', '').strip()
                if not nombre_cat:
                    flash('El nombre de la categoría es obligatorio.', 'warning')
                    return redirect(url_for('finanzas.catalogos', periodo=periodo_norm))

                nueva_c = MypeCategoria(
                    id_empresa=empresa.id_empresa,
                    tipo_movimiento=request.form.get('tipo_movimiento', 'GASTO'),
                    nombre=nombre_cat,
                    clasificacion_niif_defecto=request.form.get('clasificacion_niif_defecto', 'Gasto Administrativo'),
                    activo=True,
                )
                db.session.add(nueva_c)
                db.session.commit()
                flash('Categoría registrada correctamente.', 'success')

            elif accion == 'precargar_categorias':
                existentes = {
                    (c.tipo_movimiento, c.nombre.lower())
                    for c in MypeCategoria.query.filter_by(id_empresa=empresa.id_empresa).all()
                }
                base_mype = [
                    ('INGRESO', 'Servicios Profesionales / Consultoría', 'Ingresos Actividades Ordinarias'),
                    ('INGRESO', 'Venta de Mercadería / Productos', 'Ingresos Actividades Ordinarias'),
                    ('INGRESO', 'Otros Ingresos Operativos', 'Otros Ingresos Operativos'),
                    ('GASTO', 'Alquiler de Local / Oficina', 'Gasto Administrativo'),
                    ('GASTO', 'Servicios Básicos (Luz, Agua, Internet)', 'Gasto Administrativo'),
                    ('GASTO', 'Honorarios Profesionales y Contabilidad', 'Gasto Administrativo'),
                    ('GASTO', 'Útiles de Oficina y Suministros', 'Gasto Administrativo'),
                    ('GASTO', 'Insumos y Costo de Producción', 'Costo de Ventas / Servicio'),
                    ('GASTO', 'Movilidad, Combustible y Viáticos', 'Gasto de Ventas'),
                    ('GASTO', 'Publicidad y Marketing Digital', 'Gasto de Ventas'),
                    ('GASTO', 'Comisiones y Gastos Bancarios', 'Gasto Financiero'),
                ]
                agregadas = 0
                for tipo_m, nom, niif in base_mype:
                    if (tipo_m, nom.lower()) not in existentes:
                        db.session.add(MypeCategoria(
                            id_empresa=empresa.id_empresa,
                            tipo_movimiento=tipo_m,
                            nombre=nom,
                            clasificacion_niif_defecto=niif,
                            activo=True,
                        ))
                        agregadas += 1
                db.session.commit()
                flash(f'Se agregaron {agregadas} categorías sugeridas para MYPE.', 'success')

        except Exception as e:
            db.session.rollback()
            flash(f'Error al guardar en catálogos: {str(e)}', 'danger')

        return redirect(url_for('finanzas.catalogos', periodo=periodo_norm))

    terceros = MypeTercero.query.filter_by(
        id_empresa=empresa.id_empresa
    ).order_by(MypeTercero.activo.desc(), MypeTercero.razon_social.asc()).all()

    categorias = MypeCategoria.query.filter_by(
        id_empresa=empresa.id_empresa
    ).order_by(MypeCategoria.tipo_movimiento.asc(), MypeCategoria.nombre.asc()).all()

    return render_template(
        'catalogos.html',
        empresa=empresa,
        periodo_actual=periodo_norm,
        terceros=terceros,
        categorias=categorias,
    )


@finanzas_bp.route('/catalogos/tercero/<int:id_tercero>/toggle', methods=['POST'])
def toggle_tercero(id_tercero):
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    tercero = MypeTercero.query.get_or_404(id_tercero)
    try:
        tercero.activo = not tercero.activo
        db.session.commit()
        flash(f'Estado de "{tercero.razon_social}" actualizado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al actualizar tercero: {str(e)}', 'danger')
    return redirect(url_for('finanzas.catalogos', periodo=periodo_norm))


@finanzas_bp.route('/catalogos/categoria/<int:id_categoria>/toggle', methods=['POST'])
def toggle_categoria(id_categoria):
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    cat = MypeCategoria.query.get_or_404(id_categoria)
    try:
        cat.activo = not cat.activo
        db.session.commit()
        flash(f'Estado de categoría "{cat.nombre}" actualizado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al actualizar categoría: {str(e)}', 'danger')
    return redirect(url_for('finanzas.catalogos', periodo=periodo_norm))


@finanzas_bp.route('/configuracion', methods=['GET', 'POST'])
def configuracion():
    empresa = _obtener_o_crear_empresa()
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))

    if request.method == 'POST':
        try:
            empresa.ruc = request.form.get('ruc', '').strip()
            empresa.razon_social = request.form.get('razon_social', '').strip()
            empresa.nombre_comercial = request.form.get('nombre_comercial', '').strip()
            empresa.direccion_fiscal = request.form.get('direccion_fiscal', '').strip()
            empresa.regimen_tributario = request.form.get('regimen_tributario', 'MYPE Tributario')
            empresa.moneda_base = request.form.get('moneda_base', 'PEN')
            empresa.serie_factura = request.form.get('serie_factura', 'F001').strip().upper()
            empresa.serie_boleta = request.form.get('serie_boleta', 'B001').strip().upper()
            empresa.serie_nc_factura = request.form.get('serie_nc_factura', 'FC01').strip().upper()
            empresa.serie_nc_boleta = request.form.get('serie_nc_boleta', 'BC01').strip().upper()
            empresa.sunat_modo = request.form.get('sunat_modo', 'BETA')
            empresa.sunat_usuario_sol = request.form.get('sunat_usuario_sol', '').strip()
            empresa.sunat_api_token = request.form.get('sunat_api_token', '').strip()
            db.session.commit()
            flash('Configuración de la MYPE guardada correctamente.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Error al guardar configuración: {str(e)}', 'danger')
        return redirect(url_for('finanzas.configuracion', periodo=periodo_norm))

    return render_template('configuracion.html', empresa=empresa, periodo_actual=periodo_norm)
