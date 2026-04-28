from flask import render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app.main import main
from app import db
from app.models import Sample, MonitoringPoint, AnalysisReport, Equipment, Notification


@main.route('/')
@main.route('/index')
@login_required
def index():
    recent_samples = Sample.query.order_by(Sample.created_at.desc()).limit(5).all()
    recent_reports = AnalysisReport.query.order_by(AnalysisReport.created_at.desc()).limit(5).all()
    equipment_status = Equipment.query.all()
    unread_notifications = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).order_by(Notification.created_at.desc()).all()
    
    stats = {
        'total_samples': Sample.query.count(),
        'total_reports': AnalysisReport.query.count(),
        'pending_reviews': AnalysisReport.query.filter_by(status='reviewing').count(),
        'available_equipment': Equipment.query.filter_by(status='available').count()
    }
    
    return render_template('index.html', 
                         recent_samples=recent_samples,
                         recent_reports=recent_reports,
                         equipment_status=equipment_status,
                         unread_notifications=unread_notifications,
                         stats=stats)


@main.route('/dashboard')
@login_required
def dashboard():
    return redirect(url_for('main.index'))
