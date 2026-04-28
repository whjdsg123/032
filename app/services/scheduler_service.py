from datetime import datetime, timedelta
from flask import current_app
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from app import db
from app.models import (
    Notification, Test, Equipment, EquipmentBooking,
    AnalysisReport, BudgetConsumption, User, MonitoringPoint,
    Sample, Archive
)
from app.services.email_service import email_service
import uuid


class SchedulerService:
    def __init__(self):
        self.scheduler = None
        self.app = None
    
    def init_app(self, app):
        self.app = app
        
        if not app.config.get('SCHEDULER_ENABLED', True):
            app.logger.info('调度器已禁用')
            return
        
        self.scheduler = BackgroundScheduler(daemon=True)
        
        self._setup_jobs()
        
        self.scheduler.start()
        app.logger.info('调度器已启动')
    
    def _setup_jobs(self):
        self.scheduler.add_job(
            func=self._check_abnormal_tests,
            trigger=IntervalTrigger(hours=1),
            id='check_abnormal_tests',
            name='检查异常检测数据',
            replace_existing=True
        )
        
        self.scheduler.add_job(
            func=self._check_calibration_due,
            trigger=CronTrigger(hour=9, minute=0),
            id='check_calibration_due',
            name='检查设备校准到期',
            replace_existing=True
        )
        
        self.scheduler.add_job(
            func=self._check_pending_tasks,
            trigger=CronTrigger(hour=8, minute=30),
            id='check_pending_tasks',
            name='检查待办任务并发送提醒',
            replace_existing=True
        )
        
        self.scheduler.add_job(
            func=self._check_equipment_bookings,
            trigger=IntervalTrigger(minutes=30),
            id='check_equipment_bookings',
            name='检查设备预约状态',
            replace_existing=True
        )
        
        self.scheduler.add_job(
            func=self._auto_archive_approved_reports,
            trigger=CronTrigger(hour=22, minute=0),
            id='auto_archive_approved_reports',
            name='自动归档已批准报告',
            replace_existing=True
        )
        
        self.scheduler.add_job(
            func=self._send_daily_summary,
            trigger=CronTrigger(hour=17, minute=30),
            id='send_daily_summary',
            name='发送每日摘要',
            replace_existing=True
        )
    
    def _check_abnormal_tests(self):
        with self.app.app_context():
            abnormal_tests = Test.query.filter_by(
                is_abnormal=True
            ).all()
            
            for test in abnormal_tests:
                existing_notification = Notification.query.filter_by(
                    type='alert',
                    related_type='test',
                    related_id=test.id
                ).first()
                
                if not existing_notification:
                    sample = Sample.query.get(test.sample_id)
                    monitoring_point = MonitoringPoint.query.get(
                        sample.monitoring_point_id
                    ) if sample else None
                    
                    admins = User.query.filter(
                        User.role.in_(['admin', 'engineer'])
                    ).all()
                    
                    for admin in admins:
                        notification = Notification(
                            user_id=admin.id,
                            type='alert',
                            title='检测数据超标预警',
                            message=f'监测点：{monitoring_point.name if monitoring_point else "未知"}，'
                                   f'检测项目：{test.test_item}，'
                                   f'检测值：{test.test_value} {test.unit}，'
                                   f'标准值：{test.standard_value} {test.unit}',
                            related_type='test',
                            related_id=test.id,
                            priority='high'
                        )
                        db.session.add(notification)
                        
                        if admin.email and self.app.config.get('MAIL_SERVER'):
                            email_service.send_abnormal_alert_email(
                                admin, test, sample, monitoring_point
                            )
                    
                    db.session.commit()
    
    def _check_calibration_due(self):
        with self.app.app_context():
            today = datetime.now()
            seven_days_later = today + timedelta(days=7)
            thirty_days_later = today + timedelta(days=30)
            
            due_equipment = Equipment.query.filter(
                Equipment.next_calibration_date <= seven_days_later,
                Equipment.next_calibration_date >= today
            ).all()
            
            overdue_equipment = Equipment.query.filter(
                Equipment.next_calibration_date < today
            ).all()
            
            admins = User.query.filter(
                User.role.in_(['admin', 'engineer'])
            ).all()
            
            for eq in due_equipment + overdue_equipment:
                is_overdue = eq in overdue_equipment
                existing_notification = Notification.query.filter_by(
                    type='reminder',
                    related_type='equipment',
                    related_id=eq.id
                ).first()
                
                if not existing_notification:
                    for admin in admins:
                        notification = Notification(
                            user_id=admin.id,
                            type='reminder',
                            title=f'设备校准{"过期" if is_overdue else "即将到期"}提醒',
                            message=f'设备：{eq.name} ({eq.equipment_code})，'
                                   f'下次校准日期：{eq.next_calibration_date.strftime("%Y-%m-%d") if eq.next_calibration_date else "未知"}',
                            related_type='equipment',
                            related_id=eq.id,
                            priority='high' if is_overdue else 'normal'
                        )
                        db.session.add(notification)
                        
                        if admin.email and self.app.config.get('MAIL_SERVER'):
                            email_service.send_calibration_reminder_email(
                                admin, eq, is_overdue
                            )
                    
                    db.session.commit()
    
    def _check_pending_tasks(self):
        with self.app.app_context():
            admins = User.query.filter(
                User.role.in_(['admin', 'engineer'])
            ).all()
            
            for admin in admins:
                pending_reports = AnalysisReport.query.filter_by(
                    status='submitted'
                ).count()
                
                pending_budgets = BudgetConsumption.query.filter_by(
                    status='frozen'
                ).count()
                
                pending_bookings = EquipmentBooking.query.filter_by(
                    status='pending'
                ).count()
                
                total_pending = pending_reports + pending_budgets + pending_bookings
                
                if total_pending > 0:
                    existing_notification = Notification.query.filter_by(
                        user_id=admin.id,
                        type='task',
                        is_read=False
                    ).first()
                    
                    if not existing_notification:
                        notification = Notification(
                            user_id=admin.id,
                            type='task',
                            title='待办任务提醒',
                            message=f'您有{total_pending}个待处理任务：'
                                   f'待审核报告{pending_reports}份，'
                                   f'待审批采购{pending_budgets}笔，'
                                   f'待审批预约{pending_bookings}个',
                            related_type='task',
                            priority='normal'
                        )
                        db.session.add(notification)
                        
                        if admin.email and self.app.config.get('MAIL_SERVER'):
                            email_service.send_task_reminder_email(
                                admin, '待办任务', total_pending
                            )
                        
                        db.session.commit()
    
    def _check_equipment_bookings(self):
        with self.app.app_context():
            now = datetime.now()
            
            upcoming_bookings = EquipmentBooking.query.filter(
                EquipmentBooking.status == 'approved',
                EquipmentBooking.start_time > now,
                EquipmentBooking.start_time <= now + timedelta(hours=2)
            ).all()
            
            for booking in upcoming_bookings:
                existing_notification = Notification.query.filter_by(
                    user_id=booking.user_id,
                    type='reminder',
                    related_type='equipment_booking',
                    related_id=booking.id
                ).first()
                
                if not existing_notification:
                    equipment = Equipment.query.get(booking.equipment_id)
                    user = User.query.get(booking.user_id)
                    
                    if user:
                        notification = Notification(
                            user_id=booking.user_id,
                            type='reminder',
                            title='设备预约即将开始',
                            message=f'您预约的设备 {equipment.name if equipment else "未知"} '
                                   f'将于 {booking.start_time.strftime("%Y-%m-%d %H:%M")} 开始使用，'
                                   f'请准时前往并扫码开机。',
                            related_type='equipment_booking',
                            related_id=booking.id,
                            priority='normal'
                        )
                        db.session.add(notification)
                        
                        if user.email and self.app.config.get('MAIL_SERVER'):
                            email_service.send_email(
                                to=user.email,
                                subject='【设备预约】设备使用提醒',
                                template='email/booking_reminder',
                                user=user,
                                booking=booking,
                                equipment=equipment
                            )
                        
                        db.session.commit()
    
    def _auto_archive_approved_reports(self):
        with self.app.app_context():
            approved_reports = AnalysisReport.query.filter_by(
                status='approved'
            ).all()
            
            for report in approved_reports:
                existing_archive = Archive.query.filter_by(
                    report_id=report.id
                ).first()
                
                if not existing_archive:
                    archive_code = f'ARC-{datetime.now().strftime("%Y%m%d")}-{uuid.uuid4().hex[:6].upper()}'
                    
                    archive = Archive(
                        archive_code=archive_code,
                        report_id=report.id,
                        sample_id=report.sample_id,
                        archive_type='full',
                        storage_location='系统自动归档',
                        archivist_id=None,
                        retention_period=5
                    )
                    db.session.add(archive)
                    
                    sample = Sample.query.get(report.sample_id)
                    if sample:
                        sample.status = 'archived'
                    
                    db.session.commit()
                    
                    if report.analyst_id:
                        user = User.query.get(report.analyst_id)
                        if user:
                            notification = Notification(
                                user_id=user.id,
                                type='reminder',
                                title='报告已自动归档',
                                message=f'您的报告 {report.report_code} 已审核通过并自动归档，'
                                       f'归档编号：{archive_code}',
                                related_type='report',
                                related_id=report.id,
                                priority='normal'
                            )
                            db.session.add(notification)
                            db.session.commit()
    
    def _send_daily_summary(self):
        with self.app.app_context():
            admins = User.query.filter(
                User.role.in_(['admin', 'engineer'])
            ).all()
            
            today = datetime.now().date()
            
            samples_today = Sample.query.filter(
                db.func.date(Sample.created_at) == today
            ).count()
            
            tests_today = Test.query.filter(
                db.func.date(Test.test_time) == today
            ).count()
            
            abnormal_tests = Test.query.filter_by(
                is_abnormal=True
            ).count()
            
            pending_reports = AnalysisReport.query.filter_by(
                status='submitted'
            ).count()
            
            for admin in admins:
                if admin.email and self.app.config.get('MAIL_SERVER'):
                    email_service.send_email(
                        to=admin.email,
                        subject='【每日摘要】环保监测系统每日运行摘要',
                        template='email/daily_summary',
                        user=admin,
                        date=today,
                        samples_today=samples_today,
                        tests_today=tests_today,
                        abnormal_tests=abnormal_tests,
                        pending_reports=pending_reports
                    )
    
    def run_job_now(self, job_id):
        if self.scheduler:
            job = self.scheduler.get_job(job_id)
            if job:
                job.func()
                return True
        return False
    
    def get_jobs(self):
        if self.scheduler:
            return self.scheduler.get_jobs()
        return []


scheduler_service = SchedulerService()
