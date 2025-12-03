from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta, timezone
import json
from io import BytesIO
import shutil
from functools import wraps
import os
import sys
import tempfile
import atexit
import webbrowser
import threading
import time
import math
import pytz
from datetime import datetime, timedelta

# إعداد المنطقة الزمنية - استخدام توقيت مصر
EGYPT_TZ = pytz.timezone('Africa/Cairo')

def get_local_time():
    """الحصول على الوقت الحالي بتوقيت مصر"""
    return datetime.now(EGYPT_TZ)

def now():
    """دالة مساعدة للوقت الحالي بتوقيت مصر"""
    return get_local_time()

def format_time_for_display(dt):
    """تنسيق الوقت للعرض باللغة العربية (12 ساعة)"""
    if not dt:
        return ""
    
    # تحويل إلى توقيت مصر إذا لم يكن
    if dt.tzinfo is None:
        dt = EGYPT_TZ.localize(dt)
    elif dt.tzinfo != EGYPT_TZ:
        dt = dt.astimezone(EGYPT_TZ)
    
    # تنسيق 12 ساعة
    hour = dt.hour
    minute = dt.minute
    ampm = "ص" if hour < 12 else "م"  # المتغير اسمه ampm وليس ampp
    
    hour_12 = hour % 12
    if hour_12 == 0:
        hour_12 = 12
    
    return f"{hour_12:02d}:{minute:02d} {ampm}"  # صحح من ampp إلى ampm
    
def format_date_for_display(dt):
    """تنسيق التاريخ للعرض"""
    if not dt:
        return ""
    
    if dt.tzinfo is None:
        dt = EGYPT_TZ.localize(dt)
    elif dt.tzinfo != EGYPT_TZ:
        dt = dt.astimezone(EGYPT_TZ)
    
    return dt.strftime('%Y-%m-%d')

# حل مشكلة المسارات للتشغيل المدمج
def get_base_path():
    if getattr(sys, 'frozen', False):
        # إذا كان التطبيق مجمعاً
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return base_path

BASE_DIR = get_base_path()
print(f"المسار الأساسي: {BASE_DIR}")

os.chdir(BASE_DIR)

def get_backup_path():
    """الحصول على المسار الصحيح للنسخ الاحتياطي"""
    if getattr(sys, 'frozen', False):
        # إذا كان التطبيق مجمعاً، استخدم مجلد المستخدم
        if os.name == 'nt':  # Windows
            backup_dir = os.path.join(os.path.expanduser('~'), 'GlowUpAcademy', 'backups')
        else:  # Linux/Mac
            backup_dir = os.path.join(os.path.expanduser('~'), '.GlowUpAcademy', 'backups')
    else:
        # التطبيق عادي، استخدم المجلد الحالي
        backup_dir = os.path.join(BASE_DIR, 'backups')
    
    # إنشاء المجلد إذا لم يكن موجوداً
    if not os.path.exists(backup_dir):
        os.makedirs(backup_dir)
        print(f"✅ تم إنشاء مجلد النسخ الاحتياطي: {backup_dir}")
    
    return backup_dir

# إنشاء مجلدات ضرورية إذا لم تكن موجودة
def setup_directories():
    required_dirs = ['instance', 'backups', 'templates']
    
    for dir_name in required_dirs:
        dir_path = os.path.join(BASE_DIR, dir_name)
        if not os.path.exists(dir_path):
            os.makedirs(dir_path)
            print(f"✅ تم إنشاء مجلد: {dir_path}")

# نسخ قاعدة البيانات إذا كانت مضمنة
def setup_database():
    db_path = os.path.join(BASE_DIR, 'instance', 'glowup_academy.db')
    
    # إذا لم توجد قاعدة بيانات، سننشئها تلقائياً
    if not os.path.exists(db_path):
        print("📦 جاري إعداد قاعدة البيانات الجديدة...")

setup_directories()
setup_database()

app = Flask(__name__)
app.config['SECRET_KEY'] = 'glowup-academy-secret-key-2024'

# إعداد قاعدة البيانات مع المسار المطلق
db_path = os.path.join(BASE_DIR, 'instance', 'glowup_academy.db')
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# إعدادات الجلسة
app.config['SESSION_PERMANENT'] = False
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=24)
app.config['SESSION_TYPE'] = 'filesystem'

# إضافة دعم CORS يدوياً
@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
    return response

@app.before_request
def handle_preflight():
    if request.method == "OPTIONS":
        response = jsonify({'status': 'success'})
        response.headers.add('Access-Control-Allow-Origin', '*')
        response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
        response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
        return response

@app.before_request
def check_session():
    """التحقق من صحة الجلسة قبل كل طلب"""
    if request.endpoint in ['login', 'static', 'handle_preflight']:
        return
    
    # التحقق من وجود الجلسة وعدم انتهاء صلاحيتها
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # التحقق من أن المستخدم لا يزال موجوداً ونشطاً
    user = db.session.get(User, session.get('user_id'))
    if not user or not user.is_active:
        session.clear()
        return redirect(url_for('login'))
    
    # تحديث وقت آخر نشاط
    session['last_activity'] = get_local_time().isoformat()

db = SQLAlchemy(app)

# النماذج
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='cashier')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: get_local_time())

class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(15))
    college = db.Column(db.String(100))
    year = db.Column(db.String(20))
    email = db.Column(db.String(100))
    total_hours = db.Column(db.Float, default=0.0)
    total_spent = db.Column(db.Float, default=0.0)
    points = db.Column(db.Integer, default=0)
    membership_type = db.Column(db.String(20), default='regular')
    membership_expiry = db.Column(db.DateTime)
    free_hours_remaining = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=lambda: get_local_time())

class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    room_type = db.Column(db.String(20), nullable=False)
    billing_type = db.Column(db.String(20), nullable=False)
    hourly_rate = db.Column(db.Float, default=0.0)
    fixed_price = db.Column(db.Float, default=0.0)
    per_person_rate = db.Column(db.Float, default=0.0)
    max_tables = db.Column(db.Integer, default=1)
    is_active = db.Column(db.Boolean, default=True)

class Table(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('room.id'))
    table_number = db.Column(db.String(10), nullable=False)
    capacity = db.Column(db.Integer, default=4)
    is_available = db.Column(db.Boolean, default=True)
    room = db.relationship('Room', backref='tables')

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50))
    is_active = db.Column(db.Boolean, default=True)
    stock_quantity = db.Column(db.Integer, default=0)
    min_stock_level = db.Column(db.Integer, default=10)

class Session(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'))
    room_id = db.Column(db.Integer, db.ForeignKey('room.id'))
    table_id = db.Column(db.Integer, db.ForeignKey('table.id'))
    number_of_people = db.Column(db.Integer, default=1)
    start_time = db.Column(db.DateTime, default=lambda: get_local_time())
    end_time = db.Column(db.DateTime)
    total_hours = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, default=0.0)
    used_free_hours = db.Column(db.Float, default=0.0)
    used_points = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='active')
    customer = db.relationship('Customer', backref='sessions')
    room = db.relationship('Room', backref='sessions')
    table = db.relationship('Table', backref='sessions')

class SessionProduct(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey('session.id'))
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'))
    quantity = db.Column(db.Integer, default=1)
    unit_price = db.Column(db.Float)
    total_price = db.Column(db.Float)
    session = db.relationship('Session', backref='session_products')
    product = db.relationship('Product')

# نماذج الباقات الجديدة
class MembershipPlan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    price = db.Column(db.Float, nullable=False)
    duration_days = db.Column(db.Integer, nullable=False)
    total_hours = db.Column(db.Float, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: get_local_time())

class CustomerMembership(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey('membership_plan.id'), nullable=False)
    purchased_at = db.Column(db.DateTime, default=lambda: now())
    expires_at = db.Column(db.DateTime, nullable=False)
    remaining_hours = db.Column(db.Float, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    
    customer = db.relationship('Customer', backref='memberships')
    plan = db.relationship('MembershipPlan')

# متغير لتتبع النسخ الاحتياطي اليومي
last_backup_date = None

def get_database_path():
    """الحصول على المسار الصحيح لقاعدة البيانات"""
    # محاولة المسار في مجلد instance أولاً
    instance_path = os.path.join(BASE_DIR, 'instance', 'glowup_academy.db')
    if os.path.exists(instance_path):
        return instance_path
    
    # المسار الافتراضي
    return os.path.join(BASE_DIR, 'glowup_academy.db')

def create_json_backup():
    """إنشاء نسخة احتياطية بصيغة JSON"""
    try:
        today = get_local_time().date()
        backup_data = {
            'timestamp': get_local_time().isoformat(),
            'app_name': 'GlowUp Academy',
            'backup_type': 'daily_auto',
            'customers': [{
                'id': c.id,
                'code': c.code,
                'name': c.name,
                'phone': c.phone,
                'college': c.college,
                'year': c.year,
                'email': c.email,
                'total_hours': c.total_hours,
                'total_spent': c.total_spent,
                'points': c.points,
                'membership_type': c.membership_type,
                'membership_expiry': c.membership_expiry.isoformat() if c.membership_expiry else None,
                'free_hours_remaining': c.free_hours_remaining,
                'created_at': c.created_at.isoformat()
            } for c in Customer.query.all()],
            'sessions': [{
                'id': s.id,
                'customer_id': s.customer_id,
                'room_id': s.room_id,
                'table_id': s.table_id,
                'number_of_people': s.number_of_people,
                'start_time': s.start_time.isoformat(),
                'end_time': s.end_time.isoformat() if s.end_time else None,
                'total_hours': s.total_hours,
                'total_amount': s.total_amount,
                'used_free_hours': s.used_free_hours,
                'used_points': s.used_points,
                'status': s.status
            } for s in Session.query.all()],
            'session_products': [{
                'id': sp.id,
                'session_id': sp.session_id,
                'product_id': sp.product_id,
                'quantity': sp.quantity,
                'unit_price': sp.unit_price,
                'total_price': sp.total_price
            } for sp in SessionProduct.query.all()],
            'products': [{
                'id': p.id,
                'name': p.name,
                'price': p.price,
                'category': p.category,
                'stock_quantity': p.stock_quantity,
                'min_stock_level': p.min_stock_level,
                'is_active': p.is_active
            } for p in Product.query.all()],
            'rooms': [{
                'id': r.id,
                'name': r.name,
                'room_type': r.room_type,
                'billing_type': r.billing_type,
                'hourly_rate': r.hourly_rate,
                'fixed_price': r.fixed_price,
                'per_person_rate': r.per_person_rate,
                'max_tables': r.max_tables,
                'is_active': r.is_active
            } for r in Room.query.all()],
            'membership_plans': [{
                'id': mp.id,
                'name': mp.name,
                'price': mp.price,
                'duration_days': mp.duration_days,
                'total_hours': mp.total_hours,
                'is_active': mp.is_active
            } for mp in MembershipPlan.query.all()],
            'customer_memberships': [{
                'id': cm.id,
                'customer_id': cm.customer_id,
                'plan_id': cm.plan_id,
                'purchased_at': cm.purchased_at.isoformat(),
                'expires_at': cm.expires_at.isoformat(),
                'remaining_hours': cm.remaining_hours,
                'is_active': cm.is_active
            } for cm in CustomerMembership.query.all()]
        }
        # استخدام المسار الصحيح للنسخ الاحتياطي
        backup_dir = get_backup_path()
        backup_filename = os.path.join(backup_dir, f"backup_daily_{today}.json")
        with open(backup_filename, 'w', encoding='utf-8') as f:
            json.dump(backup_data, f, ensure_ascii=False, indent=2)
        
        print(f"✅ تم إنشاء النسخة الاحتياطية JSON: {backup_filename}")
        return backup_data
        
    except Exception as e:
        print(f"❌ خطأ في إنشاء النسخة الاحتياطية JSON: {e}")
        return None

def check_and_create_daily_backup():
    """التحقق وإنشاء نسخة احتياطية يومية إذا لم يتم إنشاؤها اليوم"""
    global last_backup_date
    try:
        today = get_local_time().date()
        
        # إذا تم إنشاء نسخة احتياطية اليوم بالفعل، لا تفعل شيئاً
        if last_backup_date == today:
            print(f"✅ تم إنشاء النسخة الاحتياطية اليوم بالفعل: {today}")
            return False
            
        # استخدام المسار الصحيح للنسخ الاحتياطي
        backup_dir = get_backup_path()
        backup_file = os.path.join(backup_dir, f'backup_{today}.db')
        db_path = get_database_path()
        
        # التحقق من وجود ملف قاعدة البيانات
        if not os.path.exists(db_path):
            print(f"⚠️ ملف قاعدة البيانات غير موجود للنسخ الاحتياطي: {db_path}")
            return False
        
        # إذا لم يتم إنشاء نسخة احتياطية اليوم
        if not os.path.exists(backup_file):
            # نسخ قاعدة البيانات
            shutil.copy2(db_path, backup_file)
            last_backup_date = today
            print(f"✅ تم إنشاء النسخة الاحتياطية اليومية: {backup_file}")
            
            # إنشاء نسخة JSON أيضاً
            create_json_backup()
            return True
        else:
            print(f"✅ النسخة الاحتياطية اليومية موجودة بالفعل: {backup_file}")
            last_backup_date = today
            return False
            
    except Exception as e:
        print(f"❌ خطأ في النسخ الاحتياطي اليومي: {e}")
        return False

# ديكورات المصادقة
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.headers.get('Content-Type') == 'application/json':
                return jsonify({'success': False, 'message': 'يجب تسجيل الدخول'}), 401
            return redirect(url_for('login'))
        
        # التحقق من آخر نشاط (30 دقيقة)
        last_activity = session.get('last_activity')
        if last_activity:
            last_activity_time = datetime.fromisoformat(last_activity)
            if get_local_time() - last_activity_time > timedelta(minutes=30):
                session.clear()
                if request.headers.get('Content-Type') == 'application/json':
                    return jsonify({'success': False, 'message': 'انتهت الجلسة، يرجى تسجيل الدخول مرة أخرى'}), 401
                return redirect(url_for('login'))
        
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.headers.get('Content-Type') == 'application/json':
                return jsonify({'success': False, 'message': 'يجب تسجيل الدخول'}), 401
            return redirect(url_for('login'))
        user = db.session.get(User, session['user_id'])
        if not user or user.role not in ['admin', 'manager']:
            if request.headers.get('Content-Type') == 'application/json':
                return jsonify({'success': False, 'message': 'غير مصرح'}), 403
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def init_database():
    """تهيئة قاعدة البيانات مع بيانات تجريبية"""
    global last_backup_date
    try:
        with app.app_context():
            # إنشاء جميع الجداول
            db.create_all()
            print("✅ Database tables created successfully!")
            
            # التحقق من وجود المستخدمين وإنشاؤهم إذا لم يكونوا موجودين
            admin_user = User.query.filter_by(username='admin').first()
            if not admin_user:
                admin_user = User(
                    username='admin',
                    password='admin123',
                    role='admin'
                )
                db.session.add(admin_user)
                print("✅ Admin user created")
            
            cashier_user = User.query.filter_by(username='cashier').first()
            if not cashier_user:
                cashier_user = User(
                    username='cashier',
                    password='cashier123',
                    role='cashier'
                )
                db.session.add(cashier_user)
                print("✅ Cashier user created")
            
            # إنشاء بعض الغرف الافتراضية إذا لم تكن موجودة
            if not Room.query.first():
                rooms_data = [
                    {
                        'name': 'WorkSpace 1',
                        'room_type': 'workspace',
                        'billing_type': 'hourly',
                        'hourly_rate': 50.0,
                        'max_tables': 10
                    },
                    {
                        'name': 'VIP Room',
                        'room_type': 'vip',
                        'billing_type': 'fixed',
                        'fixed_price': 200.0,
                        'max_tables': 1
                    },
                    {
                        'name': 'Study Space',
                        'room_type': 'study_space',
                        'billing_type': 'per_person',
                        'per_person_rate': 30.0,
                        'max_tables': 5
                    }
                ]
                
                for room_data in rooms_data:
                    room = Room(**room_data)
                    db.session.add(room)
                print("✅ Sample rooms created")
            
            # إنشاء بعض المنتجات الافتراضية إذا لم تكن موجودة
            if not Product.query.first():
                products_data = [
                    {'name': 'قهوة عربية', 'price': 15.0, 'category': 'hot_drinks', 'stock_quantity': 50},
                    {'name': 'شاي', 'price': 10.0, 'category': 'hot_drinks', 'stock_quantity': 50},
                    {'name': 'عصير برتقال', 'price': 20.0, 'category': 'cold_drinks', 'stock_quantity': 30},
                    {'name': 'مشروب غازي', 'price': 12.0, 'category': 'cold_drinks', 'stock_quantity': 40},
                    {'name': 'ساندويتش', 'price': 25.0, 'category': 'food', 'stock_quantity': 20},
                    {'name': 'كيك', 'price': 18.0, 'category': 'desserts', 'stock_quantity': 15}
                ]
                
                for product_data in products_data:
                    product = Product(**product_data)
                    db.session.add(product)
                print("✅ Sample products created")
            
            # إنشاء باقات افتراضية إذا لم تكن موجودة
            if not MembershipPlan.query.first():
                plans_data = [
                    {
                        'name': 'باقة الأساسية',
                        'price': 300.0,
                        'duration_days': 90,  # 3 شهور
                        'total_hours': 15.0
                    },
                    {
                        'name': 'باقة المتوسطة', 
                        'price': 500.0,
                        'duration_days': 180,  # 6 شهور
                        'total_hours': 30.0
                    },
                    {
                        'name': 'باقة المميزة',
                        'price': 800.0, 
                        'duration_days': 365,  # سنة
                        'total_hours': 60.0
                    }
                ]
                
                for plan_data in plans_data:
                    plan = MembershipPlan(**plan_data)
                    db.session.add(plan)
                print("✅ Sample membership plans created")
            
            # حفظ كل التغييرات
            db.session.commit()
            print("✅ All sample data saved successfully!")
            
            # التحقق من النسخ الاحتياطي اليومي
            print(f"🔍 التحقق من النسخ الاحتياطي اليومي...")
            print(f"📁 مسار قاعدة البيانات: {get_database_path()}")
            backup_created = check_and_create_daily_backup()
            if backup_created:
                print("✅ تم إنشاء النسخة الاحتياطية اليومية بنجاح")
            else:
                print("ℹ️  النسخة الاحتياطية اليومية موجودة مسبقاً")
               
    except Exception as e:
        print(f"❌ Error initializing database: {e}")
        db.session.rollback()

@app.context_processor
def utility_processor():
    def get_billing_type_text(billing_type):
        types = {
            'hourly': 'بالساعة',
            'fixed': 'سعر ثابت', 
            'per_person': 'بالفرد',
            'drinks_only': 'مشروبات فقط'
        }
        return types.get(billing_type, billing_type)
    
    def calculate_points(amount):
        return int(amount)
    
    def format_currency(amount):
        return f"{amount:.2f} ج.م"
    
    def get_current_user():
        if 'user_id' in session:
            return db.session.get(User, session['user_id'])
        return None
    
    def format_time_12h(dt):
        """تنسيق الوقت بـ 12 ساعة للعرض في القوالب"""
        return format_time_for_display(dt)
    
    def format_date(dt):
        """تنسيق التاريخ للعرض في القوالب"""
        return format_date_for_display(dt)
    
    return dict(
        get_billing_type_text=get_billing_type_text,
        calculate_points=calculate_points,
        format_currency=format_currency,
        current_user=get_current_user(),
        format_time_12h=format_time_12h,
        format_date=format_date,
        now=now
    )

# مسارات المصادقة
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        print(f"Login attempt: username={username}, password={password}")
        
        user = User.query.filter_by(username=username, password=password, is_active=True).first()
        
        if user:
            session['user_id'] = user.id
            session['username'] = user.username
            session['role'] = user.role
            session['last_activity'] = get_local_time().isoformat()
            print(f"Login successful: {user.username}")
            
            # التحقق من النسخ الاحتياطي اليومي بعد تسجيل الدخول
            check_and_create_daily_backup()
            
            return redirect(url_for('dashboard'))
        else:
            print("Login failed: Invalid credentials")
            return render_template('login.html', error='اسم المستخدم أو كلمة المرور غير صحيحة')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/api/clear-session', methods=['POST'])
def clear_session():
    """مسح جميع الجلسات (للتجربة)"""
    session.clear()
    return jsonify({'success': True, 'message': 'تم مسح الجلسات'})

@app.route('/api/check-session')
def check_session_status():
    """التحقق من حالة الجلسة الحالية"""
    if 'user_id' in session:
        user = db.session.get(User, session['user_id'])
        if user:
            return jsonify({
                'logged_in': True,
                'username': user.username,
                'role': user.role
            })
    return jsonify({'logged_in': False})

# المسارات الرئيسية
@app.route('/')
@login_required
def dashboard():
    today = get_local_time().date()
    
    stats = {
        'total_customers': Customer.query.count(),
        'active_sessions': Session.query.filter_by(status='active').count(),
        'today_revenue': db.session.query(db.func.sum(Session.total_amount))
                        .filter(db.func.date(Session.start_time) == today)
                        .scalar() or 0,
        'total_rooms': Room.query.filter_by(is_active=True).count(),
        'available_tables': Table.query.filter_by(is_available=True).count(),
        'membership_customers': Customer.query.filter(
            Customer.membership_type != 'regular',
            Customer.membership_expiry >= get_local_time()
        ).count(),
        'active_memberships': CustomerMembership.query.filter_by(is_active=True).count()
    }
    
    active_sessions = Session.query.filter_by(status='active').all()
    recent_customers = Customer.query.order_by(Customer.created_at.desc()).limit(5).all()
    
    return render_template('dashboard.html', 
                         stats=stats, 
                         active_sessions=active_sessions,
                         recent_customers=recent_customers,
                         today=today)

@app.route('/customers')
@login_required
def customers():
    customers_list = Customer.query.order_by(Customer.created_at.desc()).all()
    return render_template('customers.html', customers=customers_list)

@app.route('/sessions')
@login_required
def sessions():
    today = get_local_time().date()
    sessions_list = Session.query.filter(
        db.func.date(Session.start_time) == today
    ).order_by(Session.start_time.desc()).all()
    rooms = Room.query.filter_by(is_active=True).all()
    customers_list = Customer.query.all()
    products = Product.query.filter_by(is_active=True).all()
    
    return render_template('sessions.html', 
                         sessions=sessions_list, 
                         rooms=rooms,
                         customers=customers_list,
                         products=products,
                         today=today)

@app.route('/rooms')
@login_required
def rooms():
    rooms_list = Room.query.all()
    sessions_list = Session.query.all()
    return render_template('rooms.html', rooms=rooms_list, sessions=sessions_list)

@app.route('/products')
@login_required
def products():
    products_list = Product.query.all()
    return render_template('products.html', products=products_list)

@app.route('/inventory')
@login_required
def inventory():
    products_list = Product.query.all()
    return render_template('inventory.html', products=products_list)

@app.route('/reports')
@login_required
def reports():
    return render_template('reports.html')

@app.route('/users')
@admin_required
def users():
    users_list = User.query.all()
    return render_template('users.html', users=users_list)

# مسار الباقات الجديد
@app.route('/membership-plans')
@login_required
def membership_plans():
    plans = MembershipPlan.query.filter_by(is_active=True).all()
    return render_template('membership_plans.html', plans=plans)

# APIs الجديدة للنسخ الاحتياطي ومسح البيانات
@app.route('/api/create-backup', methods=['POST'])
@admin_required
def create_backup():
    """إنشاء نسخة احتياطية يدوية"""
    try:
        # استخدام المسار الصحيح للنسخ الاحتياطي
        backup_dir = get_backup_path()
            
        timestamp = get_local_time().strftime('%Y%m%d_%H%M%S')
        db_path = get_database_path()
        
        # التحقق من وجود ملف قاعدة البيانات
        if not os.path.exists(db_path):
            return jsonify({
                'success': False,
                'message': f'ملف قاعدة البيانات غير موجود: {db_path}'
            }), 400
        
        # نسخ قاعدة البيانات
        db_backup_filename = os.path.join(backup_dir, f"db_backup_manual_{timestamp}.db")
        shutil.copy2(db_path, db_backup_filename)
        
        # إنشاء نسخة احتياطية كملف JSON أيضاً
        backup_data = create_json_backup()
        if backup_data:
            # حفظ نسخة يدوية إضافية
            manual_backup_filename = os.path.join(backup_dir, f"backup_manual_{timestamp}.json")
            with open(manual_backup_filename, 'w', encoding='utf-8') as f:
                json.dump(backup_data, f, ensure_ascii=False, indent=2)
            
            return jsonify({
                'success': True,
                'message': 'تم إنشاء النسخة الاحتياطية بنجاح',
                'backup_files': {
                    'database': db_backup_filename,
                    'json': manual_backup_filename
                },
                'backup_info': {
                    'total_customers': len(backup_data['customers']),
                    'total_sessions': len(backup_data['sessions']),
                    'total_products': len(backup_data['products']),
                    'total_rooms': len(backup_data['rooms']),
                    'total_membership_plans': len(backup_data['membership_plans']),
                    'total_customer_memberships': len(backup_data['customer_memberships']),
                    'timestamp': backup_data['timestamp']
                },
                'backup_data': backup_data  # إرجاع البيانات للتحميل المباشر
            })
        else:
            return jsonify({
                'success': False,
                'message': 'تم نسخ قاعدة البيانات ولكن فشل إنشاء نسخة JSON'
            }), 500
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في إنشاء النسخة الاحتياطية: {str(e)}'
        }), 500

@app.route('/api/check-daily-backup', methods=['GET'])
@login_required
def check_daily_backup():
    """التحقق من النسخ الاحتياطي اليومي"""
    try:
        backup_created = check_and_create_daily_backup()
        return jsonify({
            'success': True,
            'backup_created': backup_created,
            'last_backup_date': str(last_backup_date) if last_backup_date else None
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في النسخ الاحتياطي اليومي: {str(e)}'
        }), 500

@app.route('/api/reset-all-data', methods=['POST'])
@admin_required
def reset_all_data():
    """مسح جميع البيانات التجريبية مع عمل نسخة احتياطية أولاً"""
    try:
        # عمل نسخة احتياطية قبل المسح
        backup_response = create_backup()
        if not backup_response.json['success']:
            return jsonify({
                'success': False,
                'message': 'فشل في إنشاء نسخة احتياطية قبل المسح'
            }), 500
        
        # مسح جميع الجداول بالترتيب الصحيح
        # 1. مسح منتجات الجلسات أولاً
        SessionProduct.query.delete()
        
        # 2. مسح الجلسات
        Session.query.delete()
        
        # 3. مسح عضوية العملاء
        CustomerMembership.query.delete()
        
        # 4. مسح العملاء
        Customer.query.delete()
        
        # 5. إعادة تعيين المنتجات الافتراضية فقط
        default_products = Product.query.all()
        for product in default_products:
            if product.id <= 6:  # المنتجات الافتراضية
                if product.category == 'hot_drinks':
                    product.stock_quantity = 50
                elif product.category == 'cold_drinks':
                    product.stock_quantity = 30
                elif product.category == 'food':
                    product.stock_quantity = 20
                elif product.category == 'desserts':
                    product.stock_quantity = 15
                product.min_stock_level = 10
                product.is_active = True
            else:
                # حذف المنتجات المضافة يدوياً
                db.session.delete(product)
        
        # حفظ التغييرات
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم مسح جميع البيانات بنجاح! تم إنشاء نسخة احتياطية قبل المسح.'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'حدث خطأ أثناء مسح البيانات: {str(e)}'
        }), 500

# إضافة API للنسخ الاحتياطي باستخدام GET (للتجربة)
@app.route('/api/backup', methods=['GET'])
@admin_required
def backup_database():
    """إنشاء نسخة احتياطية باستخدام GET (للتجربة)"""
    try:
        # استخدام المسار الصحيح للنسخ الاحتياطي
        backup_dir = get_backup_path()
            
        timestamp = get_local_time().strftime('%Y%m%d_%H%M%S')
        db_path = get_database_path()
        
        # التحقق من وجود ملف قاعدة البيانات
        if not os.path.exists(db_path):
            return jsonify({
                'success': False,
                'message': f'ملف قاعدة البيانات غير موجود: {db_path}'
            }), 400
        
        # نسخ قاعدة البيانات
        db_backup_filename = os.path.join(backup_dir, f"db_backup_{timestamp}.db")
        shutil.copy2(db_path, db_backup_filename)
        return jsonify({
            'success': True,
            'message': 'تم إنشاء النسخة الاحتياطية بنجاح',
            'backup_file': db_backup_filename
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في إنشاء النسخة الاحتياطية: {str(e)}'
        }), 500

# إضافة route للصفحة غير موجودة
@app.errorhandler(404)
def not_found(error):
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>404 - الصفحة غير موجودة</title>
        <style>
            body { font-family: Arial, sans-serif; text-align: center; padding: 50px; }
            h1 { color: #dc3545; }
            p { color: #666; }
        </style>
    </head>
    <body>
        <h1>❌ 404 - الصفحة غير موجودة</h1>
        <p>عذراً، الصفحة التي تبحث عنها غير موجودة.</p>
        <a href="/">العودة للصفحة الرئيسية</a>
    </body>
    </html>
    """, 404

@app.errorhandler(500)
def internal_error(error):
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>500 - خطأ في الخادم</title>
        <style>
            body { font-family: Arial, sans-serif; text-align: center; padding: 50px; }
            h1 { color: #dc3545; }
            p { color: #666; }
        </style>
    </head>
    <body>
        <h1>🚨 500 - خطأ في الخادم</h1>
        <p>عذراً، حدث خطأ داخلي في الخادم.</p>
        <a href="/">العودة للصفحة الرئيسية</a>
    </body>
    </html>
    """, 500

# API لتحميل favicon.ico لتجنب الأخطاء
@app.route('/favicon.ico')
def favicon():
    return '', 204

# APIs للعملاء
@app.route('/api/customers', methods=['POST'])
@login_required
def add_customer():
    try:
        # معالجة بيانات JSON أو FormData
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({
                'success': False,
                'message': 'بيانات غير صالحة'
            }), 400
            
        code = data.get('code', f"CUST{get_local_time().strftime('%Y%m%d%H%M%S')}")
        
        if Customer.query.filter_by(code=code).first():
            return jsonify({
                'success': False,
                'message': 'كود العميل موجود مسبقاً'
            }), 400
        
        customer = Customer(
            code=code,
            name=data['name'],
            phone=data.get('phone', ''),
            college=data.get('college', ''),
            email=data.get('email', ''),
            year=data.get('year', '')
        )
        
        db.session.add(customer)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم إضافة العميل بنجاح',
            'customer': {
                'id': customer.id,
                'code': customer.code,
                'name': customer.name
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إضافة العميل: {str(e)}'
        }), 400

@app.route('/api/customers/<int:customer_id>', methods=['PUT'])
@login_required
def update_customer(customer_id):
    try:
        customer = db.session.get(Customer, customer_id)
        if not customer:
            return jsonify({'success': False, 'message': 'العميل غير موجود'}), 404
            
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
            
        if 'name' in data:
            customer.name = data['name']
        if 'phone' in data:
            customer.phone = data.get('phone', '')
        if 'college' in data:
            customer.college = data.get('college', '')
        if 'email' in data:
            customer.email = data.get('email', '')
        if 'year' in data:
            customer.year = data.get('year', '')
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث بيانات العميل بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث البيانات: {str(e)}'
        }), 400

@app.route('/api/customers/<int:customer_id>', methods=['DELETE'])
@login_required
def delete_customer(customer_id):
    try:
        customer = db.session.get(Customer, customer_id)
        if not customer:
            return jsonify({'success': False, 'message': 'العميل غير موجود'}), 404
        
        # التحقق من وجود جلسات نشطة
        active_sessions = Session.query.filter_by(customer_id=customer_id, status='active').count()
        if active_sessions > 0:
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف عميل لديه جلسات نشطة'
            }), 400
        
        # التحقق من وجود باقات نشطة
        active_memberships = CustomerMembership.query.filter_by(
            customer_id=customer_id, 
            is_active=True
        ).count()
        
        if active_memberships > 0:
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف عميل لديه باقة نشطة. يرجى إنهاء الباقة أولاً.'
            }), 400
        
        # حذف جميع الباقات المرتبطة (غير النشطة)
        CustomerMembership.query.filter_by(customer_id=customer_id).delete()
        
        # حذف منتجات الجلسات المرتبطة
        session_ids = [s.id for s in Session.query.filter_by(customer_id=customer_id).all()]
        if session_ids:
            SessionProduct.query.filter(SessionProduct.session_id.in_(session_ids)).delete()
        
        # حذف الجلسات المرتبطة
        Session.query.filter_by(customer_id=customer_id).delete()
        
        # حذف العميل
        db.session.delete(customer)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم حذف العميل بنجاح'
        })
    
    except Exception as e:
        db.session.rollback()
        print(f"❌ خطأ في حذف العميل: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف العميل: {str(e)}'
        }), 400
        
# APIs للمنتجات
@app.route('/api/products', methods=['POST'])
@admin_required
def add_product():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({
                'success': False,
                'message': 'بيانات غير صالحة'
            }), 400
        
        if not data.get('name') or not data.get('price'):
            return jsonify({
                'success': False,
                'message': 'اسم المنتج والسعر مطلوبان'
            }), 400
        
        product = Product(
            name=data['name'],
            price=float(data['price']),
            category=data.get('category', 'other'),
            stock_quantity=data.get('stock_quantity', 0),
            min_stock_level=data.get('min_stock_level', 10)
        )
        
        db.session.add(product)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم إضافة المنتج بنجاح',
            'product': {
                'id': product.id,
                'name': product.name,
                'price': product.price,
                'category': product.category
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إضافة المنتج: {str(e)}'
        }), 400

@app.route('/api/products/<int:product_id>', methods=['PUT'])
@admin_required
def update_product(product_id):
    try:
        product = db.session.get(Product, product_id)
        if not product:
            return jsonify({'success': False, 'message': 'المنتج غير موجود'}), 404
            
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        if 'name' in data:
            product.name = data['name']
        if 'price' in data:
            product.price = float(data['price'])
        if 'category' in data:
            product.category = data['category']
        if 'is_active' in data:
            product.is_active = bool(data['is_active'])
        if 'stock_quantity' in data:
            product.stock_quantity = int(data['stock_quantity'])
        if 'min_stock_level' in data:
            product.min_stock_level = int(data['min_stock_level'])
        
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم تحديث المنتج بنجاح',
            'product': {
                'id': product.id,
                'name': product.name,
                'price': product.price,
                'category': product.category,
                'is_active': product.is_active
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث المنتج: {str(e)}'
        }), 400

@app.route('/api/products/<int:product_id>/toggle', methods=['POST'])
@admin_required
def toggle_product(product_id):
    try:
        product = db.session.get(Product, product_id)
        if not product:
            return jsonify({'success': False, 'message': 'المنتج غير موجود'}), 404
        
        product.is_active = not product.is_active
        db.session.commit()
        action = "تم تعطيل" if not product.is_active else "تم تفعيل"
        return jsonify({
            'success': True,
            'message': f'{action} المنتج بنجاح',
            'is_active': product.is_active
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تغيير حالة المنتج: {str(e)}'
        }), 400

@app.route('/api/products/<int:product_id>', methods=['DELETE'])
@admin_required
def delete_product(product_id):
    try:
        product = db.session.get(Product, product_id)
        if not product:
            return jsonify({'success': False, 'message': 'المنتج غير موجود'}), 404
        
        session_products = SessionProduct.query.filter_by(product_id=product_id).first()
        if session_products:
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف منتج مستخدم في جلسات سابقة'
            }), 400
        
        db.session.delete(product)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم حذف المنتج بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف المنتج: {str(e)}'
        }), 400

# APIs للمستخدمين
@app.route('/api/users', methods=['POST'])
@admin_required
def add_user():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({
                'success': False,
                'message': 'بيانات غير صالحة'
            }), 400
        
        if not data.get('username') or not data.get('password'):
            return jsonify({
                'success': False,
                'message': 'اسم المستخدم وكلمة المرور مطلوبان'
            }), 400
        
        if User.query.filter_by(username=data['username']).first():
            return jsonify({
                'success': False,
                'message': 'اسم المستخدم موجود مسبقاً'
            }), 400
        
        user = User(
            username=data['username'],
            password=data['password'],
            role=data.get('role', 'cashier')
        )
        
        db.session.add(user)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم إضافة المستخدم بنجاح',
            'user': {
                'id': user.id,
                'username': user.username,
                'role': user.role
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إضافة المستخدم: {str(e)}'
        }), 400

@app.route('/api/users/<int:user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    try:
        user = db.session.get(User, user_id)
        if not user:
            return jsonify({'success': False, 'message': 'المستخدم غير موجود'}), 404
            
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        if 'role' in data:
            user.role = data['role']
        if 'is_active' in data:
            user.is_active = bool(data['is_active'])
        if 'password' in data and data['password']:
            user.password = data['password']
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث بيانات المستخدم بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث البيانات: {str(e)}'
        }), 400

@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(user_id):
    try:
        user = db.session.get(User, user_id)
        if not user:
            return jsonify({'success': False, 'message': 'المستخدم غير موجود'}), 404
        
        if user.id == session.get('user_id'):
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف حسابك الشخصي'
            }), 400
        
        if user.username == 'admin':
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف مدير النظام الرئيسي'
            }), 400
        
        db.session.delete(user)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم حذف المستخدم بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف المستخدم: {str(e)}'
        }), 400

# APIs للغرف
@app.route('/api/rooms', methods=['POST'])
@admin_required
def add_room():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({
                'success': False,
                'message': 'بيانات غير صالحة'
            }), 400
        
        if not data.get('name') or not data.get('room_type') or not data.get('billing_type'):
            return jsonify({
                'success': False,
                'message': 'جميع الحقول المطلوبة يجب ملؤها'
            }), 400
        
        room = Room(
            name=data['name'],
            room_type=data['room_type'],
            billing_type=data['billing_type'],
            hourly_rate=float(data.get('hourly_rate', 0)),
            fixed_price=float(data.get('fixed_price', 0)),
            per_person_rate=float(data.get('per_person_rate', 0)),
            max_tables=int(data.get('max_tables', 1))
        )
        
        db.session.add(room)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم إضافة الغرفة بنجاح',
            'room': {
                'id': room.id,
                'name': room.name,
                'room_type': room.room_type,
                'billing_type': room.billing_type
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إضافة الغرفة: {str(e)}'
        }), 400

@app.route('/api/rooms/<int:room_id>', methods=['PUT'])
@admin_required
def update_room(room_id):
    try:
        room = db.session.get(Room, room_id)
        if not room:
            return jsonify({'success': False, 'message': 'الغرفة غير موجودة'}), 404
            
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        if 'name' in data:
            room.name = data['name']
        if 'room_type' in data:
            room.room_type = data['room_type']
        if 'billing_type' in data:
            room.billing_type = data['billing_type']
        if 'hourly_rate' in data:
            room.hourly_rate = float(data['hourly_rate']) if data['hourly_rate'] else 0.0
        if 'fixed_price' in data:
            room.fixed_price = float(data['fixed_price']) if data['fixed_price'] else 0.0
        if 'per_person_rate' in data:
            room.per_person_rate = float(data['per_person_rate']) if data['per_person_rate'] else 0.0
        if 'max_tables' in data:
            room.max_tables = int(data['max_tables']) if data['max_tables'] else 1
        if 'is_active' in data:
            room.is_active = bool(data['is_active'])
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث بيانات الغرفة بنجاح',
            'room': {
                'id': room.id,
                'name': room.name,
                'room_type': room.room_type,
                'billing_type': room.billing_type,
                'hourly_rate': room.hourly_rate,
                'fixed_price': room.fixed_price,
                'per_person_rate': room.per_person_rate,
                'max_tables': room.max_tables,
                'is_active': room.is_active
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث الغرفة: {str(e)}'
        }), 400

@app.route('/api/rooms/<int:room_id>/toggle', methods=['POST'])
@admin_required
def toggle_room(room_id):
    try:
        room = db.session.get(Room, room_id)
        if not room:
            return jsonify({'success': False, 'message': 'الغرفة غير موجودة'}), 404
        
        active_sessions = Session.query.filter_by(room_id=room_id, status='active').count()
        if active_sessions > 0 and room.is_active:
            return jsonify({
                'success': False,
                'message': 'لا يمكن تعطيل غرفة بها جلسات نشطة'
            }), 400
        
        room.is_active = not room.is_active
        db.session.commit()
        action = "تم تعطيل" if not room.is_active else "تم تفعيل"
        return jsonify({
            'success': True,
            'message': f'{action} الغرفة بنجاح',
            'is_active': room.is_active
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تغيير حالة الغرفة: {str(e)}'
        }), 400

@app.route('/api/rooms/<int:room_id>', methods=['DELETE'])
@admin_required
def delete_room(room_id):
    try:
        room = db.session.get(Room, room_id)
        if not room:
            return jsonify({'success': False, 'message': 'الغرفة غير موجودة'}), 404
        
        active_sessions = Session.query.filter_by(room_id=room_id, status='active').count()
        if active_sessions > 0:
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف غرفة بها جلسات نشطة'
            }), 400
        
        Table.query.filter_by(room_id=room_id).delete()
        Session.query.filter_by(room_id=room_id).delete()
        
        db.session.delete(room)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم حذف الغرفة بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف الغرفة: {str(e)}'
        }), 400

# APIs للجلسات
@app.route('/api/sessions', methods=['POST'])
@login_required
def start_session():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({
                'success': False,
                'message': 'بيانات غير صالحة'
            }), 400
        
        if not data.get('room_id'):
            return jsonify({
                'success': False,
                'message': 'يجب اختيار غرفة'
            }), 400
        
        customer_id = data.get('customer_id')
        if customer_id == 0 or customer_id == '0':
            customer_id = None
        
        room = db.session.get(Room, data['room_id'])
        if not room or not room.is_active:
            return jsonify({
                'success': False,
                'message': 'الغرفة غير متاحة'
            }), 400
        
        session = Session(
            customer_id=customer_id,
            room_id=data['room_id'],
            number_of_people=data.get('number_of_people', 1)
        )
        
        db.session.add(session)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم بدء الجلسة بنجاح',
            'session_id': session.id
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في بدء الجلسة: {str(e)}'
        }), 400

@app.route('/api/sessions/<int:session_id>/end', methods=['POST'])
@login_required
def end_session(session_id):
    try:
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        end_time = now()
        
        # إزالة timezone info من start_time إذا كان موجوداً
        if session.start_time.tzinfo is not None:
            session.start_time = session.start_time.replace(tzinfo=None)
        
        # إزالة timezone info من end_time إذا كان موجوداً
        if end_time.tzinfo is not None:
            end_time = end_time.replace(tzinfo=None)
        
        duration = end_time - session.start_time
        hours = round(duration.total_seconds() / 3600, 2)
        
        room = db.session.get(Room, session.room_id)
        room_cost = 0
        membership_hours_used = 0
        
        # التحقق من وجود باقة نشطة للعميل
        active_membership = None
        if session.customer:
            active_membership = CustomerMembership.query.filter(
               CustomerMembership.customer_id == session.customer.id, 
               CustomerMembership.is_active == True,
               CustomerMembership.expires_at >= get_local_time()
            ).first()
        
        # حساب تكلفة الغرفة مع مراعاة الباقة
        if room.billing_type == 'hourly':
            if active_membership and active_membership.remaining_hours > 0:
                # استخدام ساعات الباقة أولاً
                membership_hours_used = min(hours, active_membership.remaining_hours)
                paid_hours = hours - membership_hours_used
                room_cost = paid_hours * room.hourly_rate * session.number_of_people
                
                # تحديث الساعات المتبقية في الباقة
                active_membership.remaining_hours -= membership_hours_used
                if active_membership.remaining_hours <= 0:
                    active_membership.is_active = False
            else:
                room_cost = hours * room.hourly_rate * session.number_of_people
        elif room.billing_type == 'fixed':
            room_cost = room.fixed_price
        elif room.billing_type == 'per_person':
            room_cost = session.number_of_people * room.per_person_rate
        
        drinks_cost = db.session.query(db.func.sum(SessionProduct.total_price))\
                               .filter(SessionProduct.session_id == session_id)\
                               .scalar() or 0
        
        total_cost = room_cost + drinks_cost
        
        points_used = 0
        if session.customer and session.customer.points > 0:
            points_discount = min(session.customer.points, total_cost)
            total_cost -= points_discount
            points_used = points_discount
        
        session.end_time = end_time
        session.total_hours = hours
        session.total_amount = math.ceil(total_cost)  # تقريب المبلغ لأقرب رقم صحيح
        session.used_free_hours = membership_hours_used  # استخدام ساعات الباقة
        session.used_points = points_used
        session.status = 'completed'
        
        new_points = 0
        if session.customer:
            session.customer.total_hours += hours
            session.customer.total_spent += total_cost
            session.customer.points = max(0, session.customer.points - points_used)
            
            new_points = int(total_cost)
            session.customer.points += new_points
        
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم إنهاء الجلسة بنجاح',
            'total_amount': math.ceil(total_cost),
            'total_hours': hours,
            'room_cost': math.ceil(room_cost),
            'drinks_cost': math.ceil(drinks_cost),
            'membership_hours_used': membership_hours_used,
            'points_used': points_used,
            'points_earned': new_points if session.customer else 0,
            'remaining_membership_hours': active_membership.remaining_hours if active_membership else 0
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إنهاء الجلسة: {str(e)}'
        }), 400

@app.route('/api/sessions/<int:session_id>', methods=['DELETE'])
@login_required
def delete_session(session_id):
    try:
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        SessionProduct.query.filter_by(session_id=session_id).delete()
        db.session.delete(session)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم حذف الجلسة بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف الجلسة: {str(e)}'
        }), 400

# APIs مساعدة
@app.route('/api/all-customers')
@login_required
def get_all_customers():
    try:
        customers = Customer.query.order_by(Customer.name).all()
        return jsonify([{
            'id': c.id,
            'name': c.name,
            'code': c.code,
            'phone': c.phone or '',
            'college': c.college or '',
            'points': c.points
        } for c in customers])
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل العملاء: {str(e)}'
        }), 400

@app.route('/api/all-rooms')
@login_required
def get_all_rooms():
    try:
        rooms = Room.query.filter_by(is_active=True).all()
        return jsonify([{
            'id': r.id,
            'name': r.name,
            'billing_type': r.billing_type,
            'hourly_rate': r.hourly_rate,
            'fixed_price': r.fixed_price,
            'per_person_rate': r.per_person_rate
        } for r in rooms])
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل الغرف: {str(e)}'
        }), 400

@app.route('/api/available-rooms')
@login_required
def get_available_rooms():
    try:
        rooms = Room.query.filter_by(is_active=True).all()
        return jsonify([{
            'id': r.id,
            'name': r.name,
            'billing_type': r.billing_type,
            'hourly_rate': r.hourly_rate,
            'fixed_price': r.fixed_price,
            'per_person_rate': r.per_person_rate
        } for r in rooms])
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل الغرف: {str(e)}'
        }), 400

# API لإدارة المخزون
@app.route('/api/products/<int:product_id>/stock', methods=['PUT'])
@admin_required
def update_product_stock(product_id):
    try:
        product = db.session.get(Product, product_id)
        if not product:
            return jsonify({'success': False, 'message': 'المنتج غير موجود'}), 404
            
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        action = data.get('action')
        quantity = data.get('quantity', 0)
        
        if action == 'add':
            product.stock_quantity += quantity
            message = f'تم إضافة {quantity} إلى المخزون'
        elif action == 'set':
            product.stock_quantity = quantity
            message = f'تم تعيين المخزون إلى {quantity}'
        else:
            return jsonify({
                'success': False,
                'message': 'إجراء غير صحيح'
            }), 400
        
        if 'min_stock_level' in data:
            product.min_stock_level = data['min_stock_level']
        
        db.session.commit()
        return jsonify({
            'success': True,
            'message': message,
            'stock_quantity': product.stock_quantity,
            'min_stock_level': product.min_stock_level
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث المخزون: {str(e)}'
        }), 400

@app.route('/api/low-stock-products')
@login_required
def get_low_stock_products():
    try:
        low_stock_products = Product.query.filter(
            Product.stock_quantity <= Product.min_stock_level,
            Product.is_active == True
        ).all()
        return jsonify([{
            'id': p.id,
            'name': p.name,
            'stock_quantity': p.stock_quantity,
            'min_stock_level': p.min_stock_level,
            'category': p.category,
            'needs_restock': p.stock_quantity == 0
        } for p in low_stock_products])
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل المنتجات: {str(e)}'
        }), 400

# APIs للتقارير
@app.route('/api/reports', methods=['POST'])
@login_required
def generate_report():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
            
        report_type = data.get('report_type', 'daily')
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        
        today = get_local_time().date()
        if report_type == 'daily':
            start_date = today
            end_date = today
        elif report_type == 'weekly':
            start_date = today - timedelta(days=7)
            end_date = today
        elif report_type == 'monthly':
            start_date = today - timedelta(days=30)
            end_date = today
        elif report_type == 'custom' and start_date and end_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        else:
            start_date = today
            end_date = today
        
        total_sessions = Session.query.filter(
            Session.start_time >= start_date,
            Session.start_time <= end_date + timedelta(days=1)
        ).count()
        
        total_revenue = db.session.query(db.func.sum(Session.total_amount)).filter(
            Session.start_time >= start_date,
            Session.start_time <= end_date + timedelta(days=1),
            Session.status == 'completed'
        ).scalar() or 0
        
        total_customers = Customer.query.filter(
            Customer.created_at >= start_date,
            Customer.created_at <= end_date + timedelta(days=1)
        ).count()
        
        avg_session_time = db.session.query(db.func.avg(Session.total_hours)).filter(
            Session.start_time >= start_date,
            Session.start_time <= end_date + timedelta(days=1),
            Session.status == 'completed'
        ).scalar() or 0
        
        top_customers = db.session.query(
            Customer.name,
            Customer.total_hours,
            Customer.total_spent,
            Customer.points
        ).order_by(Customer.total_spent.desc()).limit(5).all()
        
        top_rooms = db.session.query(
            Room.name,
            db.func.count(Session.id).label('session_count'),
            db.func.sum(Session.total_amount).label('revenue')
        ).join(Session).filter(
            Session.start_time >= start_date,
            Session.start_time <= end_date + timedelta(days=1),
            Session.status == 'completed'
        ).group_by(Room.id).order_by(db.func.sum(Session.total_amount).desc()).limit(5).all()
        
        top_products = db.session.query(
            Product.name,
            db.func.sum(SessionProduct.quantity).label('quantity'),
            db.func.sum(SessionProduct.total_price).label('revenue')
        ).join(SessionProduct).filter(
            SessionProduct.session.has(Session.start_time >= start_date),
            SessionProduct.session.has(Session.start_time <= end_date + timedelta(days=1))
        ).group_by(Product.id).order_by(db.func.sum(SessionProduct.total_price).desc()).limit(5).all()
        
        membership_stats = {
            'total_members': CustomerMembership.query.filter_by(is_active=True).count(),
            'membership_revenue': 0,
            'used_free_hours': db.session.query(db.func.sum(Session.used_free_hours)).filter(
                Session.start_time >= start_date,
                Session.start_time <= end_date + timedelta(days=1)
            ).scalar() or 0
        }
        
        chart_data = {
            'revenue': {
                'labels': [f'Day {i+1}' for i in range(7)],
                'data': [total_revenue * (i+1)/7 for i in range(7)]
            },
            'membership': {
                'labels': ['عادي', 'بريميوم', 'VIP'],
                'data': [
                    Customer.query.filter_by(membership_type='regular').count(),
                    Customer.query.filter_by(membership_type='premium').count(),
                    Customer.query.filter_by(membership_type='vip').count()
                ]
            }
        }
        
        return jsonify({
            'success': True,
            'total_revenue': math.ceil(total_revenue),
            'total_sessions': total_sessions,
            'total_customers': total_customers,
            'avg_session_time': avg_session_time,
            'top_customers': [{
                'name': c[0],
                'total_hours': float(c[1]) if c[1] else 0.0,
                'total_spent': math.ceil(float(c[2])) if c[2] else 0.0,
                'points': c[3] if c[3] else 0
            } for c in top_customers],
            'top_rooms': [{
                'name': r[0],
                'session_count': r[1] if r[1] else 0,
                'revenue': math.ceil(float(r[2])) if r[2] else 0.0
            } for r in top_rooms],
            'top_products': [{
                'name': p[0],
                'quantity': p[1] if p[1] else 0,
                'revenue': math.ceil(float(p[2])) if p[2] else 0.0
            } for p in top_products],
            'membership_stats': membership_stats,
            'chart_data': chart_data
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في إنشاء التقرير: {str(e)}'
        }), 400
        
# في app.py - إضافة API لتفاصيل الجلسة المحدثة
@app.route('/api/sessions/<int:session_id>/updated-details')
@login_required
def get_session_updated_details(session_id):
    try:
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        # جلب المنتجات المرتبطة بالجلسة
        session_products = SessionProduct.query.filter_by(session_id=session_id).all()
        
        products_data = []
        for sp in session_products:
            products_data.append({
                'product_name': sp.product.name,
                'quantity': sp.quantity,
                'unit_price': sp.unit_price,
                'total_price': math.ceil(sp.total_price)
            })
        
        # معلومات الباقة النشطة
        membership_info = None
        if session.customer:
            active_membership = CustomerMembership.query.filter(
                CustomerMembership.customer_id == session.customer.id, 
                CustomerMembership.is_active == True,
                CustomerMembership.expires_at >= get_local_time()
            ).first()
            
            if active_membership:
                membership_info = {
                    'plan_name': active_membership.plan.name,
                    'remaining_hours': active_membership.remaining_hours,
                    'total_hours': active_membership.plan.total_hours,
                    'expires_at': active_membership.expires_at.strftime('%Y-%m-%d')
                }
        
        return jsonify({
            'success': True,
            'session': {
                'id': session.id,
                'customer_name': session.customer.name if session.customer else 'ضيف',
                'room_name': session.room.name,
                'number_of_people': session.number_of_people,
                'start_time': session.start_time.isoformat(),
                'end_time': session.end_time.isoformat() if session.end_time else None,
                'total_hours': session.total_hours,
                'total_amount': math.ceil(session.total_amount) if session.total_amount else 0,
                'used_free_hours': session.used_free_hours,
                'status': session.status
            },
            'products': products_data,
            'membership_info': membership_info
        })
    except Exception as e:
        print(f"❌ خطأ في تحميل تفاصيل الجلسة: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل تفاصيل الجلسة: {str(e)}'
        }), 400
        
# APIs إضافية للجلسات
@app.route('/api/products')
@login_required
def get_products():
    try:
        products = Product.query.filter_by(is_active=True).all()
        return jsonify([{
            'id': p.id,
            'name': p.name,
            'price': p.price,
            'category': p.category,
            'is_active': p.is_active
        } for p in products])
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل المنتجات: {str(e)}'
        }), 400

@app.route('/api/sessions/<int:session_id>')
@login_required
def get_session(session_id):
    try:
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        # تحويل التواريخ لتوقيت مصر قبل الإرجاع
        start_time = session.start_time
        if start_time.tzinfo is None:
            start_time = EGYPT_TZ.localize(start_time)
        
        end_time = session.end_time
        if end_time and end_time.tzinfo is None:
            end_time = EGYPT_TZ.localize(end_time)
        
        return jsonify({
            'id': session.id,
            'customer_id': session.customer_id,
            'room_id': session.room_id,
            'start_time': start_time.isoformat() if start_time else None,
            'end_time': end_time.isoformat() if end_time else None,
            'total_hours': session.total_hours,
            'total_amount': session.total_amount,
            'status': session.status
        })
    except Exception as e:
        print(f"Error getting session: {e}")
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل الجلسة: {str(e)}'
        }), 400

@app.route('/api/sessions/<int:session_id>/products', methods=['POST'])
@login_required
def add_session_product(session_id):
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        product_id = data.get('product_id')
        quantity = data.get('quantity', 1)
        
        if not product_id:
            return jsonify({'success': False, 'message': 'معرف المنتج مطلوب'}), 400
        
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        product = db.session.get(Product, product_id)
        if not product:
            return jsonify({'success': False, 'message': 'المنتج غير موجود'}), 404
        
        # التحقق من المخزون
        if product.stock_quantity < quantity:
            return jsonify({
                'success': False,
                'message': f'الكمية المطلوبة غير متوفيرة. المخزون الحالي: {product.stock_quantity}'
            }), 400
        
        # خصم من المخزون
        product.stock_quantity -= quantity
        
        # حساب السعر الإجمالي
        total_price = product.price * quantity
        
        session_product = SessionProduct(
            session_id=session_id,
            product_id=product_id,
            quantity=quantity,
            unit_price=product.price,
            total_price=math.ceil(total_price)  # تقريب السعر
        )
        
        db.session.add(session_product)
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم إضافة المنتج للجلسة بنجاح',
            'product': {
                'id': product.id,
                'name': product.name,
                'quantity': quantity,
                'total_price': math.ceil(total_price)
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إضافة المنتج: {str(e)}'
        }), 400

@app.route('/api/sessions/<int:session_id>/time', methods=['PUT'])
@login_required
def update_session_time(session_id):
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        print(f"🔄 بدء تعديل الجلسة #{session_id}")

        # تخزين القيم القديمة
        old_membership_hours = session.used_free_hours or 0
        old_customer_id = session.customer_id
        
        # إرجاع ساعات الباقة القديمة أولاً (إذا كانت مستخدمة)
        if old_membership_hours > 0 and session.customer:
            active_membership = CustomerMembership.query.filter(
                CustomerMembership.customer_id == session.customer.id, 
                CustomerMembership.is_active == True
            ).first()
            
            if active_membership:
                # إرجاع الساعات المستخدمة سابقاً
                active_membership.remaining_hours += old_membership_hours
                print(f"↩️ تم إرجاع {old_membership_hours} ساعة للباقة")
                
                # تفعيل الباقة إذا كانت معطلة وكانت هناك ساعات متبقية
                if active_membership.remaining_hours > 0 and not active_membership.is_active:
                    active_membership.is_active = True
                    print(f"✅ تم تفعيل الباقة مرة أخرى")

        # تحديث أوقات البدء والانتهاء
        if 'start_time' in data and data['start_time']:
            try:
                # تحويل من توقيت مصر
                dt = datetime.fromisoformat(data['start_time'].replace('Z', '+00:00'))
                dt = EGYPT_TZ.localize(dt.replace(tzinfo=None))
                session.start_time = dt
                print(f"✅ تم تحديث وقت البدء: {session.start_time}")
            except ValueError:
                return jsonify({'success': False, 'message': 'تنسيق وقت البدء غير صحيح'}), 400
        
        if 'end_time' in data and data['end_time']:
            try:
                # تحويل من توقيت مصر
                dt = datetime.fromisoformat(data['end_time'].replace('Z', '+00:00'))
                dt = EGYPT_TZ.localize(dt.replace(tzinfo=None))
                session.end_time = dt
                print(f"✅ تم تحديث وقت الانتهاء: {session.end_time}")
            except ValueError:
                return jsonify({'success': False, 'message': 'تنسيق وقت الانتهاء غير صحيح'}), 400
        
        # إعادة تعيين ساعات الباقة المستخدمة مؤقتاً
        session.used_free_hours = 0
        session.total_amount = 0
        session.total_hours = 0

        # إذا تم تحديث وقت الانتهاء، إعادة حساب كل شيء
        if session.end_time and session.start_time:
            # حساب المدة الجديدة
            duration = session.end_time - session.start_time
            hours = round(duration.total_seconds() / 3600, 2)
            session.total_hours = hours
            
            print(f"⏱️ المدة الجديدة: {hours} ساعة")

            # إعادة حساب استخدام الباقة من الصفر
            membership_hours_used = 0
            if session.customer:
                active_membership = CustomerMembership.query.filter(
                    CustomerMembership.customer_id == session.customer.id, 
                    CustomerMembership.is_active == True,
                    CustomerMembership.expires_at >= get_local_time()
                ).first()
                
                if active_membership and active_membership.remaining_hours > 0:
                    # استخدام ساعات الباقة للجلسة المعدلة
                    membership_hours_used = min(hours, active_membership.remaining_hours)
                    
                    if membership_hours_used > 0:
                        active_membership.remaining_hours -= membership_hours_used
                        session.used_free_hours = membership_hours_used
                        
                        if active_membership.remaining_hours <= 0:
                            active_membership.is_active = False
                            print(f"⏹️ تم تعطيل الباقة بعد استنفاد الساعات")
                        
                        print(f"🎫 تم استخدام {membership_hours_used} ساعة من الباقة")
                    else:
                        print(f"ℹ️ لا توجد ساعات متاحة في الباقة للاستخدام")

            # إعادة حساب تكلفة الغرفة
            room = db.session.get(Room, session.room_id)
            room_cost = 0
            
            if room.billing_type == 'hourly':
                paid_hours = hours - membership_hours_used
                room_cost = paid_hours * room.hourly_rate * session.number_of_people
                room_cost = math.ceil(room_cost)
                print(f"💰 تكلفة الغرفة: {room_cost} ج.م (ساعات مدفوعة: {paid_hours})")
            elif room.billing_type == 'fixed':
                room_cost = room.fixed_price
                print(f"💰 تكلفة الغرفة: {room_cost} ج.م (سعر ثابت)")
            elif room.billing_type == 'per_person':
                room_cost = session.number_of_people * room.per_person_rate
                room_cost = math.ceil(room_cost)
                print(f"💰 تكلفة الغرفة: {room_cost} ج.م (للشخص)")
            else:
                room_cost = 0
            
            # إعادة حساب تكلفة المشروبات
            drinks_cost = db.session.query(db.func.sum(SessionProduct.total_price))\
                                   .filter(SessionProduct.session_id == session_id)\
                                   .scalar() or 0
            drinks_cost = math.ceil(drinks_cost)
            
            # إعادة حساب إجمالي المبلغ
            total_cost = room_cost + drinks_cost
            
            # إعادة حساب النقاط المستخدمة
            points_used = 0
            if session.customer and session.customer.points > 0:
                points_discount = min(session.customer.points, total_cost)
                total_cost -= points_discount
                points_used = points_discount
                print(f"🎯 النقاط المستخدمة: {points_used}")
            
            session.total_amount = math.ceil(total_cost)
            session.used_points = points_used
            session.status = 'completed'
            
            print(f"💵 الإجمالي النهائي: {session.total_amount} ج.م (غرفة: {room_cost} + مشروبات: {drinks_cost})")
            
        elif 'end_time' in data and data['end_time'] is None:
            # إذا تم إلغاء إنهاء الجلسة
            session.end_time = None
            session.total_hours = 0
            session.total_amount = 0
            session.used_free_hours = 0
            session.status = 'active'
            print(f"🔄 تم إلغاء إنهاء الجلسة وإرجاع جميع الساعات")
        
        # تحديث حالة الجلسة إذا تم توفيرها
        if 'status' in data:
            session.status = data['status']
            print(f"📊 حالة الجلسة: {session.status}")
        
        db.session.commit()
        print("✅ تم حفظ التعديلات في قاعدة البيانات")
        
        # إعادة حساب إحصائيات العميل
        if old_customer_id:
            customer = db.session.get(Customer, old_customer_id)
            if customer:
                customer_stats = db.session.query(
                    db.func.sum(Session.total_hours).label('total_hours'),
                    db.func.sum(Session.total_amount).label('total_spent'),
                    db.func.sum(Session.used_points).label('total_points_used')
                ).filter(
                    Session.customer_id == old_customer_id,
                    Session.status == 'completed'
                ).first()
                
                if customer_stats[0] is not None:
                    customer.total_hours = customer_stats[0] or 0.0
                    customer.total_spent = customer_stats[1] or 0.0
                    # إعادة حساب النقاط
                    customer.points = max(0, int(customer.total_spent) - (customer_stats[2] or 0))
                    print(f"👤 تم تحديث إحصائيات العميل: {customer.total_hours} ساعة, {customer.total_spent} ج.م, {customer.points} نقطة")
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث وقت الجلسة بنجاح',
            'total_hours': session.total_hours,
            'membership_hours_used': session.used_free_hours,
            'total_amount': session.total_amount,
            'status': session.status,
            'customer_updated': bool(old_customer_id)
        })
    
    except Exception as e:
        db.session.rollback()
        print(f"❌ خطأ في تحديث وقت الجلسة: {str(e)}")
        import traceback
        print(f"🔍 تفاصيل الخطأ: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث وقت الجلسة: {str(e)}'
        }), 400
        
@app.route('/api/sessions/<int:session_id>/details')
@login_required
def get_session_details(session_id):
    try:
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        # جلب المنتجات المرتبطة بالجلسة
        session_products = SessionProduct.query.filter_by(session_id=session_id).all()
        
        products_data = []
        for sp in session_products:
            products_data.append({
                'product_name': sp.product.name,
                'quantity': sp.quantity,
                'unit_price': sp.unit_price,
                'total_price': math.ceil(sp.total_price)
            })
        
        # تنسيق الوقت بـ 12 ساعة
        start_time_str = format_time_for_display(session.start_time)
        end_time_str = format_time_for_display(session.end_time) if session.end_time else None
        
        return jsonify({
            'id': session.id,
            'customer_name': session.customer.name if session.customer else 'ضيف',
            'room_name': session.room.name,
            'number_of_people': session.number_of_people,
            'start_time': start_time_str,
            'end_time': end_time_str,
            'total_hours': session.total_hours,
            'total_amount': math.ceil(session.total_amount) if session.total_amount else 0,
            'status': session.status,
            'products': products_data
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل تفاصيل الجلسة: {str(e)}'
        }), 400

@app.route('/api/advanced-reports', methods=['POST'])
@login_required
def advanced_reports():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
            
        report_type = data.get('report_type', 'all')
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        
        query = Session.query
        
        if report_type == 'daily':
            today = get_local_time().date()
            query = query.filter(db.func.date(Session.start_time) == today)
        elif report_type == 'custom' and start_date and end_date:
            start = datetime.strptime(start_date, '%Y-%m-%d').date()
            end = datetime.strptime(end_date, '%Y-%m-%d').date()
            query = query.filter(
                Session.start_time >= start,
                Session.start_time <= end + timedelta(days=1)
            )
        
        sessions = query.order_by(Session.start_time.desc()).all()
        
        sessions_data = []
        for session in sessions:
            start_time_str = format_time_for_display(session.start_time)
            end_time_str = format_time_for_display(session.end_time) if session.end_time else '-'
            
            sessions_data.append({
                'id': session.id,
                'customer_name': session.customer.name if session.customer else 'ضيف',
                'room_name': session.room.name,
                'start_time': start_time_str,
                'end_time': end_time_str,
                'total_hours': session.total_hours or 0,
                'total_amount': math.ceil(session.total_amount) if session.total_amount else 0,
                'status': session.status,
                'used_free_hours': session.used_free_hours or 0
            })
        return jsonify({
            'success': True,
            'sessions': sessions_data
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في إنشاء التقرير: {str(e)}'
        }), 400

@app.route('/api/export-report')
@login_required
def export_report():
    try:
        report_type = request.args.get('type', 'daily')
        
        # إنشاء بيانات التقرير
        today = get_local_time().date()
        
        if report_type == 'daily':
            start_date = today
            end_date = today
        elif report_type == 'monthly':
            start_date = today - timedelta(days=30)
            end_date = today
        else:
            start_date = today
            end_date = today
        
        # جمع بيانات الجلسات
        sessions = Session.query.filter(
            Session.start_time >= start_date,
            Session.start_time <= end_date + timedelta(days=1)
        ).all()
        
        # إنشاء بيانات Excel مبسطة (في التطبيق الحقيقي، استخدم مكتبة مثل openpyxl)
        excel_data = {
            'report_type': report_type,
            'period': f'{start_date} إلى {end_date}',
            'total_sessions': len(sessions),
            'total_revenue': sum(math.ceil(s.total_amount or 0) for s in sessions),
            'sessions': []
        }
        
        for session in sessions:
            start_time_str = format_time_for_display(session.start_time)
            end_time_str = format_time_for_display(session.end_time) if session.end_time else ''
            
            excel_data['sessions'].append({
                'id': session.id,
                'customer': session.customer.name if session.customer else 'ضيف',
                'room': session.room.name,
                'start_time': start_time_str,
                'end_time': end_time_str,
                'hours': session.total_hours or 0,
                'amount': math.ceil(session.total_amount or 0),
                'status': session.status
            })
        
        # إرجاع البيانات كملف JSON (بدلاً من Excel في هذا الإصدار)
        # في التطبيق الحقيقي، يمكن استخدام مكتبة لإنشاء ملف Excel حقيقي
        
        response = jsonify({
            'success': True,
            'message': 'تم إنشاء التقرير بنجاح',
            'report_data': excel_data,
            'download_url': f'/api/download-report?type={report_type}&token={int(time.time())}'
        })
        
        return response
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تصدير التقرير: {str(e)}'
        }), 400

# API لتحميل التقرير
@app.route('/api/download-report')
@login_required
def download_report():
    try:
        report_type = request.args.get('type', 'daily')
        
        # إنشاء ملف نصي بسيط (بديل عن Excel في هذا الإصدار)
        today = get_local_time().date()
        filename = f"report_{report_type}_{today}.txt"
        
        content = f"تقرير {report_type} - {today}\n"
        content += "=" * 50 + "\n\n"
        
        # إضافة بيانات الجلسات
        sessions = Session.query.filter(
            db.func.date(Session.start_time) == today
        ).all()
        
        for session in sessions:
            start_time_str = format_time_for_display(session.start_time)
            customer_name = session.customer.name if session.customer else 'ضيف'
            content += f"جلسة #{session.id}: {customer_name} - {session.room.name} - {math.ceil(session.total_amount or 0)} ج.م\n"
        
        content += f"\nالإجمالي: {len(sessions)} جلسة - {sum(math.ceil(s.total_amount or 0) for s in sessions)} ج.م"
        
        # إرجاع الملف
        output = BytesIO()
        output.write(content.encode('utf-8'))
        output.seek(0)
        
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='text/plain'
        )
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل التقرير: {str(e)}'
        }), 400

# APIs الجديدة للباقات
@app.route('/api/membership-plans', methods=['POST'])
@admin_required
def add_membership_plan():
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        plan = MembershipPlan(
            name=data['name'],
            price=float(data['price']),
            duration_days=int(data['duration_days']),
            total_hours=float(data['total_hours'])
        )
        
        db.session.add(plan)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم إضافة الباقة بنجاح',
            'plan': {
                'id': plan.id,
                'name': plan.name,
                'price': plan.price,
                'duration_days': plan.duration_days,
                'total_hours': plan.total_hours
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في إضافة الباقة: {str(e)}'
        }), 400

@app.route('/api/membership-plans/<int:plan_id>', methods=['PUT'])
@admin_required
def update_membership_plan(plan_id):
    try:
        plan = db.session.get(MembershipPlan, plan_id)
        if not plan:
            return jsonify({'success': False, 'message': 'الباقة غير موجودة'}), 404
            
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        if 'name' in data:
            plan.name = data['name']
        if 'price' in data:
            plan.price = float(data['price'])
        if 'duration_days' in data:
            plan.duration_days = int(data['duration_days'])
        if 'total_hours' in data:
            plan.total_hours = float(data['total_hours'])
        if 'is_active' in data:
            plan.is_active = bool(data['is_active'])
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث الباقة بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث الباقة: {str(e)}'
        }), 400

@app.route('/api/membership-plans/<int:plan_id>', methods=['DELETE'])
@admin_required
def delete_membership_plan(plan_id):
    try:
        plan = db.session.get(MembershipPlan, plan_id)
        if not plan:
            return jsonify({'success': False, 'message': 'الباقة غير موجودة'}), 404
        
        # التحقق من وجود عملاء مشتركين في هذه الباقة
        active_memberships = CustomerMembership.query.filter_by(
            plan_id=plan_id, 
            is_active=True
        ).count()
        
        if active_memberships > 0:
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف باقة بها عملاء مشتركين نشطين'
            }), 400
        
        plan.is_active = False
        db.session.commit()
        return jsonify({
            'success': True,
            'message': 'تم حذف الباقة بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف الباقة: {str(e)}'
        }), 400

@app.route('/api/customers/<int:customer_id>/active-membership')
@login_required
def get_active_membership(customer_id):
    try:
        print(f"🔍 [DEBUG] Starting active membership search for customer {customer_id}")
        
        # استخدام الوقت المحلي للتحقق
        current_time = now()
        
        # البحث عن الباقة النشطة
        membership = CustomerMembership.query\
            .filter_by(customer_id=customer_id, is_active=True)\
            .join(MembershipPlan)\
            .first()
        
        if not membership:
            print(f"ℹ️ [DEBUG] No active membership found for customer {customer_id}")
            return jsonify({
                'success': False, 
                'message': 'لا توجد باقة نشطة'
            }), 404
        
        # حساب الأيام المتبقية بشكل صحيح
        days_remaining = 0
        if membership.expires_at:
            # إزالة timezone من التواريخ للمقارنة الصحيحة
            expires_at = membership.expires_at
            if expires_at.tzinfo is not None:
                expires_at = expires_at.replace(tzinfo=None)
            
            # تحويل current_time أيضاً إلى naive للقيام بالمقارنة
            current_time_naive = current_time.replace(tzinfo=None)
            
            if expires_at > current_time_naive:
                days_remaining = (expires_at - current_time_naive).days
        
        print(f"✅ [DEBUG] Active membership found: ID {membership.id}")
        
        # بناء الرد
        response_data = {
            'success': True,
            'membership': {
                'id': membership.id,
                'plan_name': membership.plan.name if membership.plan else "باقة غير معروفة",
                'total_hours': float(membership.plan.total_hours) if membership.plan else 0.0,
                'remaining_hours': float(membership.remaining_hours),
                'expires_at': membership.expires_at.strftime('%Y-%m-%d') if membership.expires_at else "غير محدد",
                'days_remaining': days_remaining
            }
        }
        
        print(f"✅ [DEBUG] Final response: {response_data}")
        return jsonify(response_data)
    except Exception as e:
        print(f"❌ [DEBUG] ERROR in get_active_membership: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'خطأ في تحميل بيانات الباقة'
        }), 500
        
@app.route('/api/membership-plans')
@login_required
def get_membership_plans():
    try:
        plans = MembershipPlan.query.filter_by(is_active=True).all()
        return jsonify([{
            'id': p.id,
            'name': p.name,
            'price': p.price,
            'duration_days': p.duration_days,
            'total_hours': p.total_hours
        } for p in plans])
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل الباقات: {str(e)}'
        }), 400

# API جديد لتقرير الباقات
@app.route('/api/membership-plans-report')
@login_required
def get_membership_plans_report():
    try:
        plans = MembershipPlan.query.all()
        plans_data = []
        
        for plan in plans:
            # حساب عدد المشتركين النشطين في كل باقة
            active_members = CustomerMembership.query.filter_by(
                plan_id=plan.id, 
                is_active=True
            ).count()
            
            plans_data.append({
                'id': plan.id,
                'name': plan.name,
                'price': plan.price,
                'duration_days': plan.duration_days,
                'total_hours': plan.total_hours,
                'is_active': plan.is_active,
                'active_members': active_members
            })
        
        return jsonify({
            'success': True,
            'plans': plans_data
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل تقرير الباقات: {str(e)}'
        }), 400
        
# استبدل هذه الدوال بالكود التالي:
@app.route('/api/membership-purchases')
@login_required
def get_all_membership_purchases():
    """الحصول على جميع مشتريات الباقات"""
    try:
        purchases = CustomerMembership.query\
            .join(Customer)\
            .join(MembershipPlan)\
            .order_by(CustomerMembership.purchased_at.desc())\
            .all()
        
        purchases_data = []
        for purchase in purchases:
            # حساب الأيام المتبقية - استخدام الوقت المحلي
            days_remaining = 0
            if purchase.expires_at and purchase.is_active:
                now_time = now()
                # إزالة timezone من التواريخ للمقارنة الصحيحة
                expires_at = purchase.expires_at
                if expires_at.tzinfo is not None:
                    expires_at = expires_at.replace(tzinfo=None)
                
                # تحويل now_time أيضاً إلى naive للقيام بالمقارنة
                now_time_naive = now_time.replace(tzinfo=None)
                
                if expires_at > now_time_naive:
                    days_remaining = (expires_at - now_time_naive).days
            
            # حساب الساعات المستخدمة
            used_hours = purchase.plan.total_hours - purchase.remaining_hours
            
            purchases_data.append({
                'id': purchase.id,
                'customer_id': purchase.customer_id,
                'customer_name': purchase.customer.name,
                'customer_code': purchase.customer.code,
                'plan_id': purchase.plan_id,
                'plan_name': purchase.plan.name,
                'purchased_at': purchase.purchased_at.strftime('%Y-%m-%d %H:%M'),
                'expires_at': purchase.expires_at.strftime('%Y-%m-%d'),
                'total_hours': purchase.plan.total_hours,
                'remaining_hours': purchase.remaining_hours,
                'used_hours': used_hours,
                'price': purchase.plan.price,
                'is_active': purchase.is_active,
                'days_remaining': days_remaining
            })
        
        return jsonify({
            'success': True,
            'purchases': purchases_data
        })
    except Exception as e:
        print(f"❌ Error in get_all_membership_purchases: {str(e)}")
        import traceback
        print(f"🔍 Traceback: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل مشتريات الباقات: {str(e)}'
        }), 400
        
@app.route('/api/membership-purchases/<int:purchase_id>')
@login_required
def get_membership_purchase_details(purchase_id):
    """الحصول على تفاصيل مشتريات الباقة والجلسات المستخدمة"""
    try:
        purchase = CustomerMembership.query\
            .join(Customer)\
            .join(MembershipPlan)\
            .filter(CustomerMembership.id == purchase_id)\
            .first()
        
        if not purchase:
            return jsonify({'success': False, 'message': 'شراء الباقة غير موجود'}), 404
        
        # الحصول على الجلسات التي استخدمت الباقة
        sessions = Session.query\
            .filter(
                Session.customer_id == purchase.customer_id,
                Session.used_free_hours > 0,
                Session.start_time >= purchase.purchased_at
            )\
            .order_by(Session.start_time.desc())\
            .all()
        
        sessions_data = []
        total_used_hours = 0
        
        for session in sessions:
            start_time_str = format_time_for_display(session.start_time)
            end_time_str = format_time_for_display(session.end_time) if session.end_time else None
            
            sessions_data.append({
                'id': session.id,
                'room_name': session.room.name,
                'start_time': start_time_str,
                'end_time': end_time_str,
                'total_hours': session.total_hours,
                'used_free_hours': session.used_free_hours,
                'total_amount': session.total_amount,
                'status': session.status
            })
            total_used_hours += session.used_free_hours
        
        # حساب الأيام المتبقية باستخدام الوقت المحلي
        days_remaining = 0
        if purchase.is_active and purchase.expires_at:
            now_time = now()
            # إزالة timezone من التواريخ للمقارنة الصحيحة
            expires_at = purchase.expires_at
            if expires_at.tzinfo is not None:
                expires_at = expires_at.replace(tzinfo=None)
            
            # تحويل now_time أيضاً إلى naive للقيام بالمقارنة
            now_time_naive = now_time.replace(tzinfo=None)
            
            if expires_at > now_time_naive:
                days_remaining = (expires_at - now_time_naive).days
        
        # حساب الإحصائيات
        purchase_data = {
            'id': purchase.id,
            'customer_name': purchase.customer.name,
            'customer_code': purchase.customer.code,
            'customer_phone': purchase.customer.phone or 'غير متوفر',
            'customer_college': purchase.customer.college or 'غير متوفر',
            'plan_name': purchase.plan.name,
            'purchased_at': purchase.purchased_at.strftime('%Y-%m-%d %H:%M'),
            'expires_at': purchase.expires_at.strftime('%Y-%m-%d'),
            'total_hours': purchase.plan.total_hours,
            'remaining_hours': purchase.remaining_hours,
            'used_hours': total_used_hours,
            'price': purchase.plan.price,
            'is_active': purchase.is_active,
            'days_remaining': days_remaining
        }
        
        return jsonify({
            'success': True,
            'purchase': purchase_data,
            'sessions': sessions_data
        })
    except Exception as e:
        print(f"❌ Error in get_membership_purchase_details: {str(e)}")
        import traceback
        print(f"🔍 Traceback: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل تفاصيل الباقة: {str(e)}'
        }), 400
        
@app.route('/api/membership-purchases/<int:purchase_id>', methods=['PUT'])
@login_required
def update_membership_purchase(purchase_id):
    """تعديل شراء الباقة"""
    try:
        purchase = db.session.get(CustomerMembership, purchase_id)
        if not purchase:
            return jsonify({'success': False, 'message': 'شراء الباقة غير موجود'}), 404
        
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        # التحقق من أن الساعات المتبقية لا تتجاوز الساعات الإجمالية
        if 'remaining_hours' in data:
            new_remaining_hours = float(data['remaining_hours'])
            if new_remaining_hours > purchase.plan.total_hours:
                return jsonify({
                    'success': False,
                    'message': f'الساعات المتبقية لا يمكن أن تتجاوز {purchase.plan.total_hours} ساعة'
                }), 400
            purchase.remaining_hours = new_remaining_hours
        
        if 'expires_at' in data:
            try:
                new_expires_at = datetime.strptime(data['expires_at'], '%Y-%m-%d')
                new_expires_at = EGYPT_TZ.localize(new_expires_at)
                purchase.expires_at = new_expires_at
            except ValueError:
                return jsonify({'success': False, 'message': 'تنسيق التاريخ غير صحيح'}), 400
        
        if 'is_active' in data:
            purchase.is_active = bool(data['is_active'])
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث الباقة بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error in update_membership_purchase: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث الباقة: {str(e)}'
        }), 400
        
@app.route('/api/membership-purchases/<int:purchase_id>', methods=['DELETE'])
@login_required
def delete_membership_purchase(purchase_id):
    """حذف شراء الباقة"""
    try:
        purchase = db.session.get(CustomerMembership, purchase_id)
        if not purchase:
            return jsonify({'success': False, 'message': 'شراء الباقة غير موجود'}), 404
        
        # التحقق من عدم وجود جلسات نشطة تستخدم الباقة
        active_sessions = Session.query.filter(
            Session.customer_id == purchase.customer_id,
            Session.status == 'active',
            Session.used_free_hours > 0
        ).count()
        
        if active_sessions > 0:
            return jsonify({
                'success': False,
                'message': 'لا يمكن حذف الباقة لأن العميل لديه جلسات نشطة تستخدمها'
            }), 400
        
        db.session.delete(purchase)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم حذف الباقة بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        print(f"❌ Error in delete_membership_purchase: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'خطأ في حذف الباقة: {str(e)}'
        }), 400
        
# واحتفظ بالدالة المحدثة فقط:
@app.route('/api/customers/<int:customer_id>/purchase-membership', methods=['POST'])
@login_required
def purchase_membership(customer_id):
    try:
        if request.content_type == 'application/json':
            data = request.get_json()
        else:
            data = request.form.to_dict()
            
        if not data:
            return jsonify({'success': False, 'message': 'بيانات غير صالحة'}), 400
        
        plan_id = data.get('plan_id')
        if not plan_id:
            return jsonify({'success': False, 'message': 'معرف الباقة مطلوب'}), 400
        
        customer = db.session.get(Customer, customer_id)
        if not customer:
            return jsonify({'success': False, 'message': 'العميل غير موجود'}), 404
        
        plan = db.session.get(MembershipPlan, plan_id)
        if not plan or not plan.is_active:
            return jsonify({'success': False, 'message': 'الباقة غير متاحة'}), 400
        
        # تعطيل الباقات السابقة للعميل
        CustomerMembership.query.filter_by(
            customer_id=customer_id, 
            is_active=True
        ).update({'is_active': False})
        
        # إنشاء باقة جديدة - استخدام now() للحصول على الوقت المحلي
        expires_at = now() + timedelta(days=plan.duration_days)
        membership = CustomerMembership(
            customer_id=customer_id,
            plan_id=plan_id,
            purchased_at=now(),
            expires_at=expires_at,
            remaining_hours=plan.total_hours,
            is_active=True
        )
        
        db.session.add(membership)
        
        # تحديث إحصائيات العميل
        customer.total_spent += plan.price
        customer.points += int(plan.price)  # إضافة نقاط مقابل الشراء
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'تم شراء الباقة "{plan.name}" بنجاح',
            'membership': {
                'id': membership.id,
                'plan_name': plan.name,
                'total_hours': plan.total_hours,
                'remaining_hours': membership.remaining_hours,
                'expires_at': membership.expires_at.strftime('%Y-%m-%d'),
                'price': plan.price
            }
        })
    except Exception as e:
        db.session.rollback()
        print(f"Error in purchase_membership: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'خطأ في شراء الباقة: {str(e)}'
        }), 500

# API لطباعة الفاتورة الحرارية
@app.route('/api/sessions/<int:session_id>/print-receipt', methods=['POST'])
@login_required
def print_receipt(session_id):
    try:
        session = db.session.get(Session, session_id)
        if not session:
            return jsonify({'success': False, 'message': 'الجلسة غير موجودة'}), 404
        
        # جلب بيانات الجلسة والمنتجات
        session_products = SessionProduct.query.filter_by(session_id=session_id).all()
        
        # تنسيق الوقت بـ 12 ساعة
        start_time_str = format_time_for_display(session.start_time)
        end_time_str = format_time_for_display(session.end_time) if session.end_time else 'لم تنتهي'
        
        # بناء بيانات الفاتورة
        receipt_data = {
            'session_id': session.id,
            'customer_name': session.customer.name if session.customer else 'ضيف',
            'room_name': session.room.name,
            'start_time': start_time_str,
            'end_time': end_time_str,
            'total_hours': session.total_hours or 0,
            'total_amount': math.ceil(session.total_amount or 0),
            'products': [],
            'print_time': format_time_for_display(get_local_time())
        }
        
        for sp in session_products:
            receipt_data['products'].append({
                'name': sp.product.name,
                'quantity': sp.quantity,
                'unit_price': sp.unit_price,
                'total_price': math.ceil(sp.total_price)
            })
        
        # في بيئة حقيقية، هنا سيتم إرسال البيانات للطابعة الحرارية
        # لكن حالياً سنعيد البيانات كاستجابة
        
        return jsonify({
            'success': True,
            'message': 'تم تحضير الفاتورة للطباعة',
            'receipt': receipt_data,
            'print_command': 'ESC/POS_COMMAND_HERE'  # في التطبيق الحقيقي، هذا سيكون أمر الطباعة الفعلي
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحضير الفاتورة: {str(e)}'
        }), 400

# APIs الجديدة للتحديث التلقائي والإحصائيات
@app.route('/api/customers/<int:customer_id>/stats')
@login_required
def get_customer_stats(customer_id):
    """الحصول على إحصائيات محدثة للعميل"""
    try:
        customer = db.session.get(Customer, customer_id)
        if not customer:
            return jsonify({'success': False, 'message': 'العميل غير موجود'}), 404
        
        # إعادة حساب الإحصائيات من الجلسات
        sessions_stats = db.session.query(
            db.func.sum(Session.total_hours).label('total_hours'),
            db.func.sum(Session.total_amount).label('total_spent'),
            db.func.sum(Session.used_points).label('total_points_used')
        ).filter(
            Session.customer_id == customer_id,
            Session.status == 'completed'
        ).first()
        
        # تحديث بيانات العميل
        if sessions_stats[0] is not None:
            customer.total_hours = sessions_stats[0] or 0.0
            customer.total_spent = sessions_stats[1] or 0.0
        
        # حساب النقاط من الإنفاق (1 نقطة لكل جنيه)
        customer.points = max(0, int(customer.total_spent) - (sessions_stats[2] or 0))
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'stats': {
                'total_hours': customer.total_hours,
                'total_spent': customer.total_spent,
                'points': customer.points
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في حساب إحصائيات العميل: {str(e)}'
        }), 400

@app.route('/api/realtime-stats')
@login_required
def get_realtime_stats():
    """الحصول على إحصائيات حية لجميع الأقسام"""
    try:
        # إحصائيات العملاء
        total_customers = Customer.query.count()
        customers_with_memberships = CustomerMembership.query.filter_by(is_active=True).count()
        
        # إحصائيات الجلسات اليوم
        today = get_local_time().date()
        today_sessions = Session.query.filter(
            db.func.date(Session.start_time) == today
        ).count()
        
        today_revenue = db.session.query(db.func.sum(Session.total_amount)).filter(
            db.func.date(Session.start_time) == today,
            Session.status == 'completed'
        ).scalar() or 0
        
        # إحصائيات الباقات
        active_memberships = CustomerMembership.query.filter_by(is_active=True).count()
        
        # حساب الباقات المنتهية بشكل صحيح
        now_time = now()
        now_time_naive = now_time.replace(tzinfo=None)
        
        expired_memberships = 0
        all_memberships = CustomerMembership.query.filter_by(is_active=True).all()
        for membership in all_memberships:
            expires_at = membership.expires_at
            if expires_at and expires_at.tzinfo is not None:
                expires_at = expires_at.replace(tzinfo=None)
            
            if expires_at and expires_at < now_time_naive:
                expired_memberships += 1
                # تحديث حالة الباقة
                membership.is_active = False
        
        # حفظ التغييرات إذا كان هناك باقات منتهية
        if expired_memberships > 0:
            db.session.commit()
        
        return jsonify({
            'success': True,
            'stats': {
                'total_customers': total_customers,
                'customers_with_memberships': customers_with_memberships,
                'today_sessions': today_sessions,
                'today_revenue': math.ceil(today_revenue),
                'active_memberships': active_memberships - expired_memberships,  # بعد التحديث
                'expired_memberships': expired_memberships
            }
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'خطأ في تحميل الإحصائيات: {str(e)}'
        }), 400
        
@app.route('/api/refresh-all-stats', methods=['POST'])
@login_required
def refresh_all_stats():
    """تحديث جميع الإحصائيات في النظام"""
    try:
        # تحديث إحصائيات جميع العملاء
        customers = Customer.query.all()
        for customer in customers:
            # إعادة حساب ساعات وإنفاق العميل
            customer_stats = db.session.query(
                db.func.sum(Session.total_hours).label('total_hours'),
                db.func.sum(Session.total_amount).label('total_spent'),
                db.func.sum(Session.used_points).label('total_points_used')
            ).filter(
                Session.customer_id == customer.id,
                Session.status == 'completed'
            ).first()
            
            if customer_stats[0] is not None:
                customer.total_hours = customer_stats[0] or 0.0
                customer.total_spent = customer_stats[1] or 0.0
                customer.points = max(0, int(customer.total_spent) - (customer_stats[2] or 0))
        
        # تحديث حالة الباقات
        CustomerMembership.query.filter(
            CustomerMembership.is_active == True,
            CustomerMembership.expires_at < get_local_time()
        ).update({'is_active': False})
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'تم تحديث جميع الإحصائيات بنجاح'
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'message': f'خطأ في تحديث الإحصائيات: {str(e)}'
        }), 400

def open_browser():
    """فتح المتصفح تلقائياً بعد بدء التشغيل"""
    def open_url():
        time.sleep(2)  # انتظار حتى يبدأ الخادم
        webbrowser.open('http://localhost:5000')
    if not os.environ.get("WERKZEUG_RUN_MAIN"):
        threading.Timer(1, open_url).start()

if __name__ == '__main__':
    with app.app_context():
        print("🚀 Starting GlowUp Academy Application...")
        print("📦 Initializing database...")
        init_database()
        print("✅ Database initialized successfully!")
        users = User.query.all()
        print("\n📋 Available users for login:")
        for user in users:
            print(f"   👤 Username: {user.username}, Password: {user.password}, Role: {user.role}")
        
        plans = MembershipPlan.query.all()
        print("\n🎫 Available membership plans:")
        for plan in plans:
            price_per_hour = plan.price / plan.total_hours
            print(f"   📦 {plan.name}: {plan.total_hours} ساعة - {plan.price} ج.م - {plan.duration_days} يوم - ({price_per_hour:.2f} ج.م/ساعة)")
        
        print("\n🎉 Application is ready!")
        print("🌐 Starting server on http://localhost:5000")
        print("\n🔑 You can login with:")
        print("   - Username: admin, Password: admin123 (Admin)")
        print("   - Username: cashier, Password: cashier123 (Cashier)")
        
        # فتح المتصفح تلقائياً
        open_browser()
    
    # تشغيل التطبيق بدون debug mode للإنتاج
    app.run(debug=False, host='0.0.0.0', port=5000)