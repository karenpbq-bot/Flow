from datetime import datetime
from decimal import Decimal
from flask import Blueprint, render_template, request, redirect, url_for, flash
from models import db, MypeEmpresa, MypeIngreso, MypeGasto, MypeComprobante

finanzas_bp = Blueprint('finanzas', __name__)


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


@finanzas_bp.route('/emitir')
def emitir():
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    flash('El módulo Emitir SUNAT está en preparación.', 'info')
    return redirect(url_for('finanzas.resumen', periodo=periodo_norm))


@finanzas_bp.route('/ingresos')
def ingresos():
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    flash('El módulo de Ingresos está en preparación.', 'info')
    return redirect(url_for('finanzas.resumen', periodo=periodo_norm))


@finanzas_bp.route('/gastos')
def gastos():
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    flash('El módulo de Gastos (con lector QR) será el siguiente en activarse.', 'info')
    return redirect(url_for('finanzas.resumen', periodo=periodo_norm))


@finanzas_bp.route('/catalogos')
def catalogos():
    periodo_norm, _, _ = _rango_periodo(request.args.get('periodo') or datetime.now().strftime('%Y-%m'))
    flash('El módulo de Catálogos está en preparación.', 'info')
    return redirect(url_for('finanzas.resumen', periodo=periodo_norm))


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
