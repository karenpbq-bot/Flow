from datetime import datetime, date
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class MypeEmpresa(db.Model):
    __tablename__ = 'mype_empresa'

    id_empresa = db.Column(db.Integer, primary_key=True)
    ruc = db.Column(db.String(11), unique=True, nullable=False)
    razon_social = db.Column(db.String(200), nullable=False)
    nombre_comercial = db.Column(db.String(150))
    direccion_fiscal = db.Column(db.String(250))
    regimen_tributario = db.Column(db.String(50), default='MYPE Tributario')
    moneda_base = db.Column(db.String(3), default='PEN')

    serie_factura = db.Column(db.String(10), default='F001')
    serie_boleta = db.Column(db.String(10), default='B001')
    serie_nc_factura = db.Column(db.String(10), default='FC01')
    serie_nc_boleta = db.Column(db.String(10), default='BC01')

    sunat_modo = db.Column(db.String(20), default='BETA')
    sunat_usuario_sol = db.Column(db.String(100))
    sunat_api_token = db.Column(db.String(255))
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)


class MypeTercero(db.Model):
    __tablename__ = 'mype_terceros'

    id_tercero = db.Column(db.Integer, primary_key=True)
    id_empresa = db.Column(db.Integer, db.ForeignKey('mype_empresa.id_empresa'), nullable=False)
    tipo_tercero = db.Column(db.String(20), default='CLIENTE')
    tipo_doc = db.Column(db.String(5), default='6')
    numero_doc = db.Column(db.String(20))
    razon_social = db.Column(db.String(200), nullable=False)
    direccion = db.Column(db.String(250))
    correo = db.Column(db.String(120))
    telefono = db.Column(db.String(30))
    activo = db.Column(db.Boolean, default=True)


class MypeCategoria(db.Model):
    __tablename__ = 'mype_categorias'

    id_categoria = db.Column(db.Integer, primary_key=True)
    id_empresa = db.Column(db.Integer, db.ForeignKey('mype_empresa.id_empresa'), nullable=False)
    tipo_movimiento = db.Column(db.String(20), nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    clasificacion_niif_defecto = db.Column(db.String(80))
    activo = db.Column(db.Boolean, default=True)


class MypeComprobante(db.Model):
    __tablename__ = 'mype_comprobantes'

    id_comprobante = db.Column(db.Integer, primary_key=True)
    id_empresa = db.Column(db.Integer, db.ForeignKey('mype_empresa.id_empresa'), nullable=False)
    id_tercero = db.Column(db.Integer, db.ForeignKey('mype_terceros.id_tercero'))
    tipo_comprobante = db.Column(db.String(50), nullable=False)
    serie = db.Column(db.String(10), nullable=False)
    correlativo = db.Column(db.Integer, nullable=False)
    fecha_emision = db.Column(db.Date, default=date.today, nullable=False)
    moneda = db.Column(db.String(3), default='PEN')
    tipo_cambio = db.Column(db.Numeric(10, 4), default=1.0000)
    op_gravadas = db.Column(db.Numeric(12, 2), default=0.00)
    op_exoneradas = db.Column(db.Numeric(12, 2), default=0.00)
    op_inafectas = db.Column(db.Numeric(12, 2), default=0.00)
    monto_igv = db.Column(db.Numeric(12, 2), default=0.00)
    importe_total = db.Column(db.Numeric(12, 2), default=0.00)
    estado_sunat = db.Column(db.String(30), default='Borrador')
    hash_cpe = db.Column(db.String(120))
    enlace_pdf = db.Column(db.String(300))
    enlace_xml = db.Column(db.String(300))
    enlace_cdr = db.Column(db.String(300))
    observaciones = db.Column(db.String(300))
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    tercero = db.relationship('MypeTercero', lazy=True)


class MypeIngreso(db.Model):
    __tablename__ = 'mype_ingresos'

    id_ingreso = db.Column(db.Integer, primary_key=True)
    id_empresa = db.Column(db.Integer, db.ForeignKey('mype_empresa.id_empresa'), nullable=False)
    id_tercero = db.Column(db.Integer, db.ForeignKey('mype_terceros.id_tercero'))
    id_categoria = db.Column(db.Integer, db.ForeignKey('mype_categorias.id_categoria'))
    id_comprobante = db.Column(db.Integer, db.ForeignKey('mype_comprobantes.id_comprobante'))

    fecha_emision = db.Column(db.Date, default=date.today, nullable=False)
    fecha_cobro = db.Column(db.Date)
    estado_cobro = db.Column(db.String(20), default='Cobrado')
    tipo_comprobante = db.Column(db.String(50), default='Factura')
    serie_numero = db.Column(db.String(30))
    clasificacion_niif = db.Column(db.String(80), default='Ingresos Actividades Ordinarias')

    moneda = db.Column(db.String(3), default='PEN')
    tipo_cambio = db.Column(db.Numeric(10, 4), default=1.0000)
    base_imponible = db.Column(db.Numeric(12, 2), default=0.00)
    monto_igv = db.Column(db.Numeric(12, 2), default=0.00)
    total_ingreso = db.Column(db.Numeric(12, 2), default=0.00)
    medio_cobro = db.Column(db.String(40), default='Transferencia')
    observaciones = db.Column(db.String(300))
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    tercero = db.relationship('MypeTercero', lazy=True)
    categoria = db.relationship('MypeCategoria', lazy=True)


class MypeGasto(db.Model):
    __tablename__ = 'mype_gastos'

    id_gasto = db.Column(db.Integer, primary_key=True)
    id_empresa = db.Column(db.Integer, db.ForeignKey('mype_empresa.id_empresa'), nullable=False)
    id_tercero = db.Column(db.Integer, db.ForeignKey('mype_terceros.id_tercero'))
    id_categoria = db.Column(db.Integer, db.ForeignKey('mype_categorias.id_categoria'))

    fecha_emision = db.Column(db.Date, default=date.today, nullable=False)
    fecha_pago = db.Column(db.Date)
    estado_pago = db.Column(db.String(20), default='Pagado')
    tipo_comprobante = db.Column(db.String(50), default='Factura')
    serie_numero = db.Column(db.String(30))
    clasificacion_niif = db.Column(db.String(80), default='Gasto Administrativo')
    condicion_tributaria = db.Column(db.String(50), default='Deducible con sustento')

    moneda = db.Column(db.String(3), default='PEN')
    tipo_cambio = db.Column(db.Numeric(10, 4), default=1.0000)
    base_imponible = db.Column(db.Numeric(12, 2), default=0.00)
    igv_credito_fiscal = db.Column(db.String(30), default='Crédito fiscal')
    monto_igv = db.Column(db.Numeric(12, 2), default=0.00)
    total_gasto = db.Column(db.Numeric(12, 2), default=0.00)
    medio_pago = db.Column(db.String(40), default='Transferencia')
    centro_costo = db.Column(db.String(80))

    origen_registro = db.Column(db.String(30), default='Manual')
    qr_raw = db.Column(db.Text)
    archivo_comprobante_url = db.Column(db.String(300))
    observaciones = db.Column(db.String(300))
    creado_en = db.Column(db.DateTime, default=datetime.utcnow)

    tercero = db.relationship('MypeTercero', lazy=True)
    categoria = db.relationship('MypeCategoria', lazy=True)
