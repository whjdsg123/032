from datetime import datetime, timedelta
import uuid
from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app.equipment import equipment
from app import db
from app.models import (
    Equipment, EquipmentBooking, EquipmentUsageLog, 
    MonitoringPoint, User, Notification
)


def generate_qr_code():
    return f'EQ-{uuid.uuid4().hex[:12].upper()}'


@equipment.route('/')
@login_required
def index():
    equipment_list = Equipment.query.order_by(Equipment.type, Equipment.name).all()
    
    equipment_types = {}
    for eq in equipment_list:
        if eq.type not in equipment_types:
            equipment_types[eq.type] = []
        equipment_types[eq.type].append(eq)
    
    return render_template('equipment/index.html', 
                         equipment_list=equipment_list,
                         equipment_types=equipment_types)


@equipment.route('/create', methods=['GET', 'POST'])
@login_required
def create_equipment():
    if not current_user.has_role('admin'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('equipment.index'))
    
    if request.method == 'POST':
        equipment_code = request.form.get('equipment_code')
        
        existing = Equipment.query.filter_by(equipment_code=equipment_code).first()
        if existing:
            flash('设备编号已存在', 'danger')
            return redirect(url_for('equipment.create_equipment'))
        
        last_calibration = request.form.get('last_calibration_date')
        calibration_interval = int(request.form.get('calibration_interval_days', 365))
        
        next_calibration = None
        if last_calibration:
            last_calibration_date = datetime.strptime(last_calibration, '%Y-%m-%d')
            next_calibration = last_calibration_date + timedelta(days=calibration_interval)
        
        equipment_item = Equipment(
            equipment_code=equipment_code,
            name=request.form.get('name'),
            type=request.form.get('type'),
            model=request.form.get('model'),
            serial_number=request.form.get('serial_number'),
            status=request.form.get('status', 'available'),
            location=request.form.get('location'),
            last_calibration_date=datetime.strptime(last_calibration, '%Y-%m-%d') if last_calibration else None,
            next_calibration_date=next_calibration,
            calibration_interval_days=calibration_interval,
            purchase_date=datetime.strptime(request.form.get('purchase_date'), '%Y-%m-%d') if request.form.get('purchase_date') else None
        )
        db.session.add(equipment_item)
        db.session.commit()
        
        flash('设备创建成功', 'success')
        return redirect(url_for('equipment.view_equipment', equipment_id=equipment_item.id))
    
    return render_template('equipment/create_equipment.html')


@equipment.route('/<int:equipment_id>')
@login_required
def view_equipment(equipment_id):
    equipment_item = Equipment.query.get_or_404(equipment_id)
    bookings = EquipmentBooking.query.filter_by(
        equipment_id=equipment_id
    ).order_by(EquipmentBooking.start_time.desc()).limit(10).all()
    
    usage_logs = EquipmentUsageLog.query.filter_by(
        equipment_id=equipment_id
    ).order_by(EquipmentUsageLog.start_time.desc()).limit(10).all()
    
    return render_template('equipment/view_equipment.html',
                         equipment=equipment_item,
                         bookings=bookings,
                         usage_logs=usage_logs)


@equipment.route('/<int:equipment_id>/book', methods=['GET', 'POST'])
@login_required
def book_equipment(equipment_id):
    equipment_item = Equipment.query.get_or_404(equipment_id)
    
    if equipment_item.status == 'maintenance':
        flash('该设备正在维护中，无法预约', 'danger')
        return redirect(url_for('equipment.view_equipment', equipment_id=equipment_id))
    
    if equipment_item.calibration_status == 'overdue':
        flash('该设备校准已过期，需要先校准后才能预约使用', 'danger')
        return redirect(url_for('equipment.view_equipment', equipment_id=equipment_id))
    
    if equipment_item.permission_level == 'critical' and not current_user.has_role('admin'):
        flash('该设备为关键设备，只有管理员可以预约', 'danger')
        return redirect(url_for('equipment.view_equipment', equipment_id=equipment_id))
    
    if equipment_item.permission_level == 'restricted' and current_user.role == 'technician':
        flash('该设备为受限设备，需要工程师或管理员审批后才能使用', 'info')
    
    if request.method == 'POST':
        start_time_str = request.form.get('start_time')
        end_time_str = request.form.get('end_time')
        
        try:
            start_time = datetime.strptime(start_time_str, '%Y-%m-%dT%H:%M')
            end_time = datetime.strptime(end_time_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('时间格式错误', 'danger')
            return redirect(url_for('equipment.book_equipment', equipment_id=equipment_id))
        
        if start_time >= end_time:
            flash('结束时间必须晚于开始时间', 'danger')
            return redirect(url_for('equipment.book_equipment', equipment_id=equipment_id))
        
        overlapping_bookings = EquipmentBooking.query.filter(
            EquipmentBooking.equipment_id == equipment_id,
            EquipmentBooking.status.in_(['pending', 'approved', 'in_use']),
            EquipmentBooking.start_time < end_time,
            EquipmentBooking.end_time > start_time
        ).all()
        
        if overlapping_bookings:
            flash('该时间段已被预约，请选择其他时间', 'danger')
            return redirect(url_for('equipment.book_equipment', equipment_id=equipment_id))
        
        booking = EquipmentBooking(
            equipment_id=equipment_id,
            user_id=current_user.id,
            purpose=request.form.get('purpose'),
            start_time=start_time,
            end_time=end_time,
            status='pending'
        )
        
        if equipment_item.can_book_auto_approve(current_user):
            booking.status = 'approved'
            booking.approved_by_id = current_user.id
        
        db.session.add(booking)
        db.session.commit()
        
        if booking.status == 'approved':
            approval_message = f'设备预约成功（自动批准）'
            if equipment_item.permission_level == 'restricted':
                approval_message += '（您拥有工程师权限）'
            flash(approval_message, 'success')
        else:
            flash(f'设备预约已提交，等待审批（该设备为{equipment_item.permission_level}级别）', 'info')
            
            admins = User.query.filter(User.role.in_(['admin', 'engineer'])).all()
            for admin in admins:
                notification = Notification(
                    user_id=admin.id,
                    type='approval',
                    title=f'新的设备预约申请（{equipment_item.permission_level}级别）',
                    message=f'用户 {current_user.username} 申请预约设备 {equipment_item.name} ({equipment_item.equipment_code})，'
                           f'权限级别：{equipment_item.permission_level}，'
                           f'时间：{start_time.strftime("%Y-%m-%d %H:%M")} 至 {end_time.strftime("%Y-%m-%d %H:%M")}',
                    related_type='equipment_booking',
                    related_id=booking.id,
                    priority='high' if equipment_item.permission_level == 'critical' else 'normal'
                )
                db.session.add(notification)
            db.session.commit()
        
        return redirect(url_for('equipment.view_booking', booking_id=booking.id))
    
    future_bookings = EquipmentBooking.query.filter(
        EquipmentBooking.equipment_id == equipment_id,
        EquipmentBooking.status.in_(['pending', 'approved']),
        EquipmentBooking.end_time > datetime.now()
    ).all()
    
    return render_template('equipment/book_equipment.html',
                         equipment=equipment_item,
                         future_bookings=future_bookings,
                         permission_level=equipment_item.permission_level,
                         calibration_status=equipment_item.calibration_status)


@equipment.route('/bookings')
@login_required
def my_bookings():
    bookings = EquipmentBooking.query.filter_by(
        user_id=current_user.id
    ).order_by(EquipmentBooking.created_at.desc()).all()
    
    return render_template('equipment/my_bookings.html', bookings=bookings)


@equipment.route('/bookings/<int:booking_id>')
@login_required
def view_booking(booking_id):
    booking = EquipmentBooking.query.get_or_404(booking_id)
    equipment_item = Equipment.query.get(booking.equipment_id)
    
    return render_template('equipment/view_booking.html',
                         booking=booking,
                         equipment=equipment_item)


@equipment.route('/bookings/pending')
@login_required
def pending_bookings():
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限查看此页面', 'danger')
        return redirect(url_for('equipment.my_bookings'))
    
    pending = EquipmentBooking.query.filter_by(
        status='pending'
    ).order_by(EquipmentBooking.created_at.desc()).all()
    
    return render_template('equipment/pending_bookings.html', bookings=pending)


@equipment.route('/bookings/<int:booking_id>/approve', methods=['POST'])
@login_required
def approve_booking(booking_id):
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('equipment.my_bookings'))
    
    booking = EquipmentBooking.query.get_or_404(booking_id)
    
    if booking.status != 'pending':
        flash('只有待审批状态的预约可以批准', 'danger')
        return redirect(url_for('equipment.view_booking', booking_id=booking_id))
    
    booking.status = 'approved'
    booking.approved_by_id = current_user.id
    db.session.commit()
    
    notification = Notification(
        user_id=booking.user_id,
        type='approval',
        title='设备预约已批准',
        message=f'您的设备预约已批准。设备：{Equipment.query.get(booking.equipment_id).name}，时间：{booking.start_time.strftime("%Y-%m-%d %H:%M")} 至 {booking.end_time.strftime("%Y-%m-%d %H:%M")}',
        related_type='equipment_booking',
        related_id=booking.id,
        priority='normal'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('预约已批准', 'success')
    return redirect(url_for('equipment.view_booking', booking_id=booking_id))


@equipment.route('/bookings/<int:booking_id>/reject', methods=['POST'])
@login_required
def reject_booking(booking_id):
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('equipment.my_bookings'))
    
    booking = EquipmentBooking.query.get_or_404(booking_id)
    
    if booking.status != 'pending':
        flash('只有待审批状态的预约可以拒绝', 'danger')
        return redirect(url_for('equipment.view_booking', booking_id=booking_id))
    
    booking.status = 'rejected'
    booking.approved_by_id = current_user.id
    db.session.commit()
    
    notification = Notification(
        user_id=booking.user_id,
        type='alert',
        title='设备预约被拒绝',
        message=f'您的设备预约已被拒绝。设备：{Equipment.query.get(booking.equipment_id).name}',
        related_type='equipment_booking',
        related_id=booking.id,
        priority='high'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('预约已拒绝', 'warning')
    return redirect(url_for('equipment.view_booking', booking_id=booking_id))


@equipment.route('/bookings/<int:booking_id>/cancel', methods=['POST'])
@login_required
def cancel_booking(booking_id):
    booking = EquipmentBooking.query.get_or_404(booking_id)
    
    if booking.user_id != current_user.id and not current_user.has_role('admin'):
        flash('您没有权限取消此预约', 'danger')
        return redirect(url_for('equipment.my_bookings'))
    
    if booking.status not in ['pending', 'approved']:
        flash('只有待审批或已批准状态的预约可以取消', 'danger')
        return redirect(url_for('equipment.view_booking', booking_id=booking_id))
    
    booking.status = 'cancelled'
    db.session.commit()
    
    flash('预约已取消', 'info')
    return redirect(url_for('equipment.my_bookings'))


@equipment.route('/bookings/<int:booking_id>/start-use', methods=['GET', 'POST'])
@login_required
def start_use_equipment(booking_id):
    booking = EquipmentBooking.query.get_or_404(booking_id)
    equipment_item = Equipment.query.get(booking.equipment_id)
    
    if booking.user_id != current_user.id:
        flash('您不是此预约的用户', 'danger')
        return redirect(url_for('equipment.my_bookings'))
    
    if booking.status != 'approved':
        flash('只有已批准的预约可以开始使用', 'danger')
        return redirect(url_for('equipment.view_booking', booking_id=booking_id))
    
    calibration_status = equipment_item.calibration_status
    
    if calibration_status == 'never_calibrated':
        flash('该设备从未校准过，无法使用，请先联系管理员校准', 'danger')
        return redirect(url_for('equipment.view_booking', booking_id=booking_id))
    
    if calibration_status == 'overdue':
        flash('该设备校准已过期，无法使用，请先联系管理员重新校准', 'danger')
        return redirect(url_for('equipment.view_booking', booking_id=booking_id))
    
    if request.method == 'POST':
        qr_code = request.form.get('qr_code')
        
        expected_qr = f'EQ-{equipment_item.equipment_code}'
        if qr_code != expected_qr and qr_code != equipment_item.equipment_code:
            flash('QR码验证失败，请扫描正确的设备二维码', 'danger')
            return redirect(url_for('equipment.start_use_equipment', booking_id=booking_id))
        
        calibration_status_map = {
            'calibrated': '校准有效',
            'due_soon': '校准即将到期',
            'overdue': '校准已过期',
            'never_calibrated': '从未校准'
        }
        
        actual_calibration_status = calibration_status_map.get(calibration_status, 'unknown')
        
        if equipment_item.last_calibration_date:
            calibration_info = f'上次校准：{equipment_item.last_calibration_date.strftime("%Y-%m-%d")}'
            if equipment_item.next_calibration_date:
                calibration_info += f'，下次校准：{equipment_item.next_calibration_date.strftime("%Y-%m-%d")}'
        else:
            calibration_info = '无校准记录'
        
        usage_log = EquipmentUsageLog(
            equipment_id=equipment_item.id,
            user_id=current_user.id,
            booking_id=booking_id,
            qr_code=qr_code,
            start_time=datetime.now(),
            calibration_status_before=actual_calibration_status,
            notes=f'自动获取校准状态：{actual_calibration_status}。{calibration_info}'
        )
        db.session.add(usage_log)
        
        booking.status = 'in_use'
        equipment_item.status = 'in_use'
        db.session.commit()
        
        status_message = '设备已扫码开机，开始使用'
        if calibration_status == 'due_soon':
            status_message += f'。注意：该设备校准即将到期（{equipment_item.next_calibration_date.strftime("%Y-%m-%d")}），请尽快安排校准'
        
        flash(status_message, 'success' if calibration_status == 'calibrated' else 'warning')
        return redirect(url_for('equipment.usage_log', log_id=usage_log.id))
    
    calibration_status_display = {
        'calibrated': ('校准有效', 'success'),
        'due_soon': ('校准即将到期', 'warning'),
        'overdue': ('校准已过期', 'danger'),
        'never_calibrated': ('从未校准', 'danger')
    }
    
    display_status, alert_type = calibration_status_display.get(calibration_status, ('未知状态', 'info'))
    
    return render_template('equipment/start_use.html',
                         booking=booking,
                         equipment=equipment_item,
                         expected_qr=f'EQ-{equipment_item.equipment_code}',
                         calibration_status=display_status,
                         calibration_alert_type=alert_type,
                         last_calibration_date=equipment_item.last_calibration_date,
                         next_calibration_date=equipment_item.next_calibration_date)


@equipment.route('/usage/<int:log_id>')
@login_required
def usage_log(log_id):
    log = EquipmentUsageLog.query.get_or_404(log_id)
    equipment_item = Equipment.query.get(log.equipment_id)
    booking = EquipmentBooking.query.get(log.booking_id) if log.booking_id else None
    
    return render_template('equipment/usage_log.html',
                         log=log,
                         equipment=equipment_item,
                         booking=booking)


@equipment.route('/usage/<int:log_id>/end', methods=['POST'])
@login_required
def end_use_equipment(log_id):
    log = EquipmentUsageLog.query.get_or_404(log_id)
    
    if log.user_id != current_user.id and not current_user.has_role('admin'):
        flash('您没有权限结束此使用记录', 'danger')
        return redirect(url_for('equipment.my_bookings'))
    
    if log.end_time:
        flash('此使用记录已结束', 'danger')
        return redirect(url_for('equipment.usage_log', log_id=log_id))
    
    equipment_item = Equipment.query.get(log.equipment_id)
    booking = EquipmentBooking.query.get(log.booking_id)
    
    log.end_time = datetime.now()
    log.usage_duration_minutes = int((log.end_time - log.start_time).total_seconds() / 60)
    log.calibration_status_after = 'calibrated'
    db.session.commit()
    
    if booking:
        booking.status = 'completed'
    
    equipment_item.status = 'available'
    db.session.commit()
    
    flash(f'设备使用结束，使用时长：{log.usage_duration_minutes} 分钟', 'success')
    return redirect(url_for('equipment.usage_log', log_id=log_id))


@equipment.route('/calibration-due')
@login_required
def calibration_due():
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限查看此页面', 'danger')
        return redirect(url_for('equipment.index'))
    
    today = datetime.now()
    thirty_days_later = today + timedelta(days=30)
    
    due_equipment = Equipment.query.filter(
        Equipment.next_calibration_date <= thirty_days_later,
        Equipment.next_calibration_date >= today
    ).all()
    
    overdue_equipment = Equipment.query.filter(
        Equipment.next_calibration_date < today
    ).all()
    
    return render_template('equipment/calibration_due.html',
                         due_equipment=due_equipment,
                         overdue_equipment=overdue_equipment)


@equipment.route('/<int:equipment_id>/update-calibration', methods=['POST'])
@login_required
def update_calibration(equipment_id):
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('equipment.index'))
    
    equipment_item = Equipment.query.get_or_404(equipment_id)
    
    calibration_date_str = request.form.get('calibration_date')
    calibration_date = datetime.strptime(calibration_date_str, '%Y-%m-%d')
    
    equipment_item.last_calibration_date = calibration_date
    equipment_item.next_calibration_date = calibration_date + timedelta(
        days=equipment_item.calibration_interval_days
    )
    equipment_item.status = 'calibrated'
    
    db.session.commit()
    
    flash('设备校准记录已更新', 'success')
    return redirect(url_for('equipment.view_equipment', equipment_id=equipment_id))
