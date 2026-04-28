from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app import db, login_manager


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, index=True)
    email = db.Column(db.String(120), unique=True, index=True)
    password_hash = db.Column(db.String(128))
    role = db.Column(db.String(20), default='technician')  # technician, engineer, admin
    department = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    samples = db.relationship('Sample', backref='collector', lazy='dynamic')
    analysis_reports = db.relationship('AnalysisReport', backref='analyst', lazy='dynamic')
    equipment_bookings = db.relationship('EquipmentBooking', backref='user', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic')
    
    @property
    def password(self):
        raise AttributeError('password is not a readable attribute')
    
    @password.setter
    def password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def verify_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def has_role(self, role):
        return self.role == role or self.role == 'admin'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


class MonitoringPoint(db.Model):
    __tablename__ = 'monitoring_points'
    
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(200))
    description = db.Column(db.Text)
    type = db.Column(db.String(50))  # air, water, soil, noise
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    samples = db.relationship('Sample', backref='monitoring_point', lazy='dynamic')
    budgets = db.relationship('Budget', backref='monitoring_point', lazy='dynamic')


class Sample(db.Model):
    __tablename__ = 'samples'
    
    id = db.Column(db.Integer, primary_key=True)
    sample_code = db.Column(db.String(50), unique=True, nullable=False)
    monitoring_point_id = db.Column(db.Integer, db.ForeignKey('monitoring_points.id'))
    collector_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    sample_type = db.Column(db.String(50))  # air, water, soil
    collection_time = db.Column(db.DateTime, default=datetime.utcnow)
    collection_location = db.Column(db.String(200))
    status = db.Column(db.String(20), default='collected')  # collected, testing, analyzed, archived
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    tests = db.relationship('Test', backref='sample', lazy='dynamic')
    analysis_reports = db.relationship('AnalysisReport', backref='sample', lazy='dynamic')


class Test(db.Model):
    __tablename__ = 'tests'
    
    id = db.Column(db.Integer, primary_key=True)
    sample_id = db.Column(db.Integer, db.ForeignKey('samples.id'))
    test_item = db.Column(db.String(100), nullable=False)  # e.g., PM2.5, pH, COD
    test_method = db.Column(db.String(200))
    test_value = db.Column(db.Float)
    unit = db.Column(db.String(20))
    standard_value = db.Column(db.Float)
    is_abnormal = db.Column(db.Boolean, default=False)
    test_time = db.Column(db.DateTime, default=datetime.utcnow)
    tester_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    
    tester = db.relationship('User', backref='conducted_tests')


class AnalysisReport(db.Model):
    __tablename__ = 'analysis_reports'
    
    id = db.Column(db.Integer, primary_key=True)
    report_code = db.Column(db.String(50), unique=True, nullable=False)
    sample_id = db.Column(db.Integer, db.ForeignKey('samples.id'))
    analyst_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    report_content = db.Column(db.Text)
    conclusion = db.Column(db.Text)
    recommendations = db.Column(db.Text)
    has_abnormal_data = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(20), default='draft')  # draft, submitted, reviewing, approved, rejected
    duplicate_check_status = db.Column(db.String(20), default='pending')  # pending, checked, confirmed
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    review_comments = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    submitted_at = db.Column(db.DateTime)
    reviewed_at = db.Column(db.DateTime)
    
    reviewer = db.relationship('User', backref='reviewed_reports', foreign_keys=[reviewer_id])


class Archive(db.Model):
    __tablename__ = 'archives'
    
    id = db.Column(db.Integer, primary_key=True)
    archive_code = db.Column(db.String(50), unique=True, nullable=False)
    report_id = db.Column(db.Integer, db.ForeignKey('analysis_reports.id'))
    sample_id = db.Column(db.Integer, db.ForeignKey('samples.id'))
    archive_type = db.Column(db.String(50))  # sample, report, full
    storage_location = db.Column(db.String(200))
    archivist_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    archived_at = db.Column(db.DateTime, default=datetime.utcnow)
    retention_period = db.Column(db.Integer)  # in years
    disposal_date = db.Column(db.DateTime)
    
    archivist = db.relationship('User', backref='archived_items')


class Budget(db.Model):
    __tablename__ = 'budgets'
    
    id = db.Column(db.Integer, primary_key=True)
    monitoring_point_id = db.Column(db.Integer, db.ForeignKey('monitoring_points.id'))
    year = db.Column(db.Integer, nullable=False)
    total_budget = db.Column(db.Float, default=0.0)
    reagents_budget = db.Column(db.Float, default=0.0)
    consumables_budget = db.Column(db.Float, default=0.0)
    equipment_budget = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    consumptions = db.relationship('BudgetConsumption', backref='budget', lazy='dynamic')
    
    @property
    def remaining_reagents(self):
        consumed = sum(c.amount for c in self.consumptions.filter_by(
            item_type='reagent', status='approved'
        ).all())
        return self.reagents_budget - consumed
    
    @property
    def remaining_consumables(self):
        consumed = sum(c.amount for c in self.consumptions.filter_by(
            item_type='consumable', status='approved'
        ).all())
        return self.consumables_budget - consumed
    
    @property
    def frozen_reagents(self):
        return sum(c.amount for c in self.consumptions.filter_by(
            item_type='reagent', status='frozen'
        ).all())
    
    @property
    def frozen_consumables(self):
        return sum(c.amount for c in self.consumptions.filter_by(
            item_type='consumable', status='frozen'
        ).all())


class BudgetConsumption(db.Model):
    __tablename__ = 'budget_consumptions'
    
    id = db.Column(db.Integer, primary_key=True)
    budget_id = db.Column(db.Integer, db.ForeignKey('budgets.id'))
    item_type = db.Column(db.String(20))  # reagent, consumable, equipment
    item_name = db.Column(db.String(100))
    quantity = db.Column(db.Integer, default=1)
    unit_price = db.Column(db.Float)
    amount = db.Column(db.Float)
    purpose = db.Column(db.String(200))
    requester_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    status = db.Column(db.String(20), default='frozen')  # frozen, approved, rejected, released
    approved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    approved_at = db.Column(db.DateTime)
    
    requester = db.relationship('User', backref='budget_requests', foreign_keys=[requester_id])
    approver = db.relationship('User', backref='budget_approvals', foreign_keys=[approved_by_id])


class DuplicateCheck(db.Model):
    __tablename__ = 'duplicate_checks'
    
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey('analysis_reports.id'))
    checked_at = db.Column(db.DateTime, default=datetime.utcnow)
    check_result = db.Column(db.String(20))  # clear, duplicate, similar
    similar_report_id = db.Column(db.Integer, db.ForeignKey('analysis_reports.id'))
    similarity_score = db.Column(db.Float)
    notes = db.Column(db.Text)
    
    similar_report = db.relationship('AnalysisReport', foreign_keys=[similar_report_id])


class Equipment(db.Model):
    __tablename__ = 'equipment'
    
    id = db.Column(db.Integer, primary_key=True)
    equipment_code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(50))  # flue_gas_analyzer, water_sampler, etc.
    model = db.Column(db.String(50))
    serial_number = db.Column(db.String(100))
    status = db.Column(db.String(20), default='available')  # available, in_use, maintenance, calibrated
    permission_level = db.Column(db.String(20), default='standard')  # standard, restricted, critical
    location = db.Column(db.String(200))
    last_calibration_date = db.Column(db.DateTime)
    next_calibration_date = db.Column(db.DateTime)
    calibration_interval_days = db.Column(db.Integer, default=365)
    purchase_date = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    bookings = db.relationship('EquipmentBooking', backref='equipment', lazy='dynamic')
    usage_logs = db.relationship('EquipmentUsageLog', backref='equipment', lazy='dynamic')
    
    @property
    def is_calibration_due(self):
        if self.next_calibration_date:
            return datetime.utcnow() >= self.next_calibration_date
        return False
    
    @property
    def calibration_status(self):
        if not self.last_calibration_date:
            return 'never_calibrated'
        
        if self.is_calibration_due:
            return 'overdue'
        
        if self.next_calibration_date:
            days_until_due = (self.next_calibration_date - datetime.utcnow()).days
            if days_until_due <= 7:
                return 'due_soon'
        
        return 'calibrated'
    
    def can_book_auto_approve(self, user):
        if user.has_role('admin'):
            return True
        
        if self.permission_level == 'critical':
            return False
        
        if self.permission_level == 'restricted':
            return user.has_role('engineer')
        
        return user.has_role('engineer')


class EquipmentBooking(db.Model):
    __tablename__ = 'equipment_bookings'
    
    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    purpose = db.Column(db.String(200))
    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, approved, rejected, completed, cancelled
    approved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    approver = db.relationship('User', backref='equipment_approvals', foreign_keys=[approved_by_id])


class EquipmentUsageLog(db.Model):
    __tablename__ = 'equipment_usage_logs'
    
    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    booking_id = db.Column(db.Integer, db.ForeignKey('equipment_bookings.id'))
    qr_code = db.Column(db.String(100))
    start_time = db.Column(db.DateTime)
    end_time = db.Column(db.DateTime)
    usage_duration_minutes = db.Column(db.Integer)
    calibration_status_before = db.Column(db.String(50))
    calibration_status_after = db.Column(db.String(50))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='equipment_usage')
    booking = db.relationship('EquipmentBooking', backref='usage_logs')


class Notification(db.Model):
    __tablename__ = 'notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    type = db.Column(db.String(50))  # alert, task, reminder, approval
    title = db.Column(db.String(200))
    message = db.Column(db.Text)
    related_type = db.Column(db.String(50))  # sample, report, equipment, budget
    related_id = db.Column(db.Integer)
    is_read = db.Column(db.Boolean, default=False)
    is_email_sent = db.Column(db.Boolean, default=False)
    priority = db.Column(db.String(20), default='normal')  # low, normal, high, critical
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    read_at = db.Column(db.DateTime)


class AlertThreshold(db.Model):
    __tablename__ = 'alert_thresholds'
    
    id = db.Column(db.Integer, primary_key=True)
    monitoring_point_id = db.Column(db.Integer, db.ForeignKey('monitoring_points.id'))
    test_item = db.Column(db.String(100), nullable=False)
    warning_threshold = db.Column(db.Float)
    critical_threshold = db.Column(db.Float)
    unit = db.Column(db.String(20))
    enabled = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class InventoryItem(db.Model):
    __tablename__ = 'inventory_items'
    
    id = db.Column(db.Integer, primary_key=True)
    item_code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    type = db.Column(db.String(20))  # reagent, consumable, equipment_part
    category = db.Column(db.String(50))
    unit = db.Column(db.String(20))
    unit_price = db.Column(db.Float, default=0.0)
    current_quantity = db.Column(db.Integer, default=0)
    min_quantity = db.Column(db.Integer, default=10)
    max_quantity = db.Column(db.Integer, default=100)
    location = db.Column(db.String(100))
    supplier = db.Column(db.String(100))
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    transactions = db.relationship('InventoryTransaction', backref='item', lazy='dynamic')
    
    @property
    def is_low_stock(self):
        return self.current_quantity <= self.min_quantity
    
    @property
    def is_out_of_stock(self):
        return self.current_quantity <= 0


class InventoryTransaction(db.Model):
    __tablename__ = 'inventory_transactions'
    
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('inventory_items.id'))
    transaction_type = db.Column(db.String(20))  # in, out, adjust
    quantity = db.Column(db.Integer, nullable=False)
    previous_quantity = db.Column(db.Integer)
    new_quantity = db.Column(db.Integer)
    unit_price = db.Column(db.Float)
    total_amount = db.Column(db.Float)
    purpose = db.Column(db.String(200))
    monitoring_point_id = db.Column(db.Integer, db.ForeignKey('monitoring_points.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    budget_consumption_id = db.Column(db.Integer, db.ForeignKey('budget_consumptions.id'))
    reference_number = db.Column(db.String(50))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    monitoring_point = db.relationship('MonitoringPoint', backref='inventory_transactions')
    user = db.relationship('User', backref='inventory_transactions')
    budget_consumption = db.relationship('BudgetConsumption', backref='inventory_transactions')
