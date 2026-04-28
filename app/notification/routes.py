from datetime import datetime, timedelta
from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app.notification import notification
from app import db
from app.models import (
    Notification, Test, Equipment, EquipmentBooking,
    AlertThreshold, MonitoringPoint, Sample, User
)


@notification.route('/')
@login_required
def index():
    notifications = Notification.query.filter_by(
        user_id=current_user.id
    ).order_by(Notification.created_at.desc()).all()
    
    unread_count = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).count()
    
    return render_template('notification/index.html',
                         notifications=notifications,
                         unread_count=unread_count)


@notification.route('/unread')
@login_required
def unread():
    notifications = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).order_by(Notification.created_at.desc()).all()
    
    return render_template('notification/unread.html',
                         notifications=notifications)


@notification.route('/<int:notification_id>')
@login_required
def view(notification_id):
    notification_item = Notification.query.get_or_404(notification_id)
    
    if notification_item.user_id != current_user.id and not current_user.has_role('admin'):
        flash('您没有权限查看此通知', 'danger')
        return redirect(url_for('notification.index'))
    
    if not notification_item.is_read:
        notification_item.is_read = True
        notification_item.read_at = datetime.now()
        db.session.commit()
    
    related_url = get_related_url(notification_item)
    
    return render_template('notification/view.html',
                         notification=notification_item,
                         related_url=related_url)


def get_related_url(notification_item):
    if notification_item.related_type == 'sample':
        return url_for('monitoring.view_sample', sample_id=notification_item.related_id)
    elif notification_item.related_type == 'report':
        return url_for('monitoring.view_report', report_id=notification_item.related_id)
    elif notification_item.related_type == 'equipment':
        return url_for('equipment.view_equipment', equipment_id=notification_item.related_id)
    elif notification_item.related_type == 'equipment_booking':
        return url_for('equipment.view_booking', booking_id=notification_item.related_id)
    elif notification_item.related_type == 'budget':
        return url_for('budget.view_consumption', consumption_id=notification_item.related_id)
    return None


@notification.route('/mark-read/<int:notification_id>', methods=['POST'])
@login_required
def mark_read(notification_id):
    notification_item = Notification.query.get_or_404(notification_id)
    
    if notification_item.user_id != current_user.id:
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('notification.index'))
    
    notification_item.is_read = True
    notification_item.read_at = datetime.now()
    db.session.commit()
    
    return redirect(request.referrer or url_for('notification.index'))


@notification.route('/mark-unread/<int:notification_id>', methods=['POST'])
@login_required
def mark_unread(notification_id):
    notification_item = Notification.query.get_or_404(notification_id)
    
    if notification_item.user_id != current_user.id:
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('notification.index'))
    
    notification_item.is_read = False
    notification_item.read_at = None
    db.session.commit()
    
    return redirect(request.referrer or url_for('notification.index'))


@notification.route('/mark-all-read', methods=['POST'])
@login_required
def mark_all_read():
    notifications = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).all()
    
    for n in notifications:
        n.is_read = True
        n.read_at = datetime.now()
    
    db.session.commit()
    
    flash('所有通知已标记为已读', 'success')
    return redirect(url_for('notification.index'))


@notification.route('/alerts')
@login_required
def alerts():
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限查看此页面', 'danger')
        return redirect(url_for('notification.index'))
    
    alerts = Notification.query.filter(
        Notification.user_id == current_user.id,
        Notification.type.in_(['alert', 'critical'])
    ).order_by(Notification.created_at.desc()).all()
    
    return render_template('notification/alerts.html', alerts=alerts)


@notification.route('/tasks')
@login_required
def tasks():
    pending_tasks = []
    
    if current_user.has_role('engineer') or current_user.has_role('admin'):
        from app.models import AnalysisReport, BudgetConsumption, EquipmentBooking
        
        pending_reports = AnalysisReport.query.filter_by(
            status='submitted'
        ).all()
        for report in pending_reports:
            pending_tasks.append({
                'type': 'report_review',
                'title': f'待审核报告：{report.report_code}',
                'description': f'提交人：{report.analyst.username if report.analyst else "未知"}',
                'url': url_for('review.view_report_for_review', report_id=report.id),
                'created_at': report.submitted_at
            })
        
        pending_budgets = BudgetConsumption.query.filter_by(
            status='frozen'
        ).all()
        for budget in pending_budgets:
            pending_tasks.append({
                'type': 'budget_approval',
                'title': f'待审批采购：{budget.item_name}',
                'description': f'申请人：{budget.requester.username if budget.requester else "未知"}，金额：{budget.amount:.2f}元',
                'url': url_for('budget.view_consumption', consumption_id=budget.id),
                'created_at': budget.created_at
            })
        
        pending_bookings = EquipmentBooking.query.filter_by(
            status='pending'
        ).all()
        for booking in pending_bookings:
            pending_tasks.append({
                'type': 'equipment_approval',
                'title': f'待审批设备预约',
                'description': f'申请人：{booking.user.username if booking.user else "未知"}，设备：{Equipment.query.get(booking.equipment_id).name if booking.equipment_id else "未知"}',
                'url': url_for('equipment.view_booking', booking_id=booking.id),
                'created_at': booking.created_at
            })
    
    my_submissions = []
    if current_user.has_role('technician') or current_user.has_role('engineer'):
        from app.models import AnalysisReport, BudgetConsumption
        
        my_reports = AnalysisReport.query.filter_by(
            analyst_id=current_user.id,
            status='reviewing'
        ).all()
        for report in my_reports:
            my_submissions.append({
                'type': 'my_report',
                'title': f'报告审核中：{report.report_code}',
                'description': f'审核人：{report.reviewer.username if report.reviewer else "待认领"}',
                'url': url_for('monitoring.view_report', report_id=report.id),
                'created_at': report.submitted_at
            })
        
        my_budgets = BudgetConsumption.query.filter_by(
            requester_id=current_user.id,
            status='frozen'
        ).all()
        for budget in my_budgets:
            my_submissions.append({
                'type': 'my_budget',
                'title': f'采购申请审批中：{budget.item_name}',
                'description': f'金额：{budget.amount:.2f}元',
                'url': url_for('budget.view_consumption', consumption_id=budget.id),
                'created_at': budget.created_at
            })
    
    return render_template('notification/tasks.html',
                         pending_tasks=pending_tasks,
                         my_submissions=my_submissions)


@notification.route('/check-abnormal-tests', methods=['GET'])
@login_required
def check_abnormal_tests():
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('notification.index'))
    
    abnormal_tests = Test.query.filter_by(is_abnormal=True).all()
    
    for test in abnormal_tests:
        existing_notification = Notification.query.filter_by(
            type='alert',
            related_type='sample',
            related_id=test.sample_id
        ).first()
        
        if not existing_notification:
            sample = Sample.query.get(test.sample_id)
            monitoring_point = MonitoringPoint.query.get(sample.monitoring_point_id) if sample else None
            
            admins = User.query.filter(User.role.in_(['admin', 'engineer'])).all()
            for admin in admins:
                notification = Notification(
                    user_id=admin.id,
                    type='alert',
                    title='检测数据超标预警',
                    message=f'监测点：{monitoring_point.name if monitoring_point else "未知"}，检测项目：{test.test_item}，检测值：{test.test_value} {test.unit}，标准值：{test.standard_value} {test.unit}',
                    related_type='sample',
                    related_id=test.sample_id,
                    priority='high'
                )
                db.session.add(notification)
    
    db.session.commit()
    
    flash(f'已检查异常数据，共发现 {len(abnormal_tests)} 条异常记录', 'info')
    return redirect(url_for('notification.alerts'))


@notification.route('/check-calibration-due', methods=['GET'])
@login_required
def check_calibration_due():
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('notification.index'))
    
    today = datetime.now()
    seven_days_later = today + timedelta(days=7)
    
    due_equipment = Equipment.query.filter(
        Equipment.next_calibration_date <= seven_days_later,
        Equipment.next_calibration_date >= today
    ).all()
    
    overdue_equipment = Equipment.query.filter(
        Equipment.next_calibration_date < today
    ).all()
    
    for eq in due_equipment + overdue_equipment:
        existing_notification = Notification.query.filter_by(
            type='reminder',
            related_type='equipment',
            related_id=eq.id
        ).first()
        
        if not existing_notification:
            is_overdue = eq in overdue_equipment
            admins = User.query.filter(User.role.in_(['admin', 'engineer'])).all()
            for admin in admins:
                notification = Notification(
                    user_id=admin.id,
                    type='reminder',
                    title=f'设备校准{"过期" if is_overdue else "即将到期"}提醒',
                    message=f'设备：{eq.name} ({eq.equipment_code})，下次校准日期：{eq.next_calibration_date.strftime("%Y-%m-%d") if eq.next_calibration_date else "未知"}',
                    related_type='equipment',
                    related_id=eq.id,
                    priority='high' if is_overdue else 'normal'
                )
                db.session.add(notification)
    
    db.session.commit()
    
    flash(f'已检查校准到期设备，共发现 {len(due_equipment)} 台即将到期，{len(overdue_equipment)} 台已过期', 'info')
    return redirect(url_for('notification.index'))


@notification.route('/api/unread-count')
@login_required
def api_unread_count():
    count = Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).count()
    return jsonify({'count': count})
