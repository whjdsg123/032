from flask import current_app, render_template
from flask_mail import Message, Mail
from threading import Thread
from app import db
from app.models import Notification, User


class EmailService:
    def __init__(self):
        self.mail = None
    
    def init_app(self, app):
        self.mail = Mail(app)
    
    def send_async_email(self, app, msg):
        with app.app_context():
            try:
                self.mail.send(msg)
                return True
            except Exception as e:
                current_app.logger.error(f'邮件发送失败: {str(e)}')
                return False
    
    def send_email(self, to, subject, template, **kwargs):
        if not self.mail:
            current_app.logger.warning('邮件服务未初始化')
            return False
        
        app = current_app._get_current_object()
        msg = Message(
            subject,
            sender=current_app.config.get('MAIL_DEFAULT_SENDER', 'noreply@example.com'),
            recipients=[to]
        )
        msg.body = render_template(template + '.txt', **kwargs)
        msg.html = render_template(template + '.html', **kwargs)
        
        thr = Thread(target=self.send_async_email, args=[app, msg])
        thr.start()
        return True
    
    def send_notification_email(self, notification):
        user = User.query.get(notification.user_id)
        if not user or not user.email:
            return False
        
        subject_map = {
            'alert': '【预警】环保监测系统预警通知',
            'task': '【任务】环保监测系统任务提醒',
            'reminder': '【提醒】环保监测系统提醒通知',
            'approval': '【审批】环保监测系统审批通知'
        }
        
        subject = subject_map.get(notification.type, '【通知】环保监测系统通知')
        
        result = self.send_email(
            to=user.email,
            subject=subject,
            template='email/notification',
            user=user,
            notification=notification
        )
        
        if result:
            notification.is_email_sent = True
            db.session.commit()
        
        return result
    
    def send_abnormal_alert_email(self, user, test, sample, monitoring_point):
        subject = '【超标预警】检测数据超标提醒'
        
        return self.send_email(
            to=user.email,
            subject=subject,
            template='email/abnormal_alert',
            user=user,
            test=test,
            sample=sample,
            monitoring_point=monitoring_point
        )
    
    def send_calibration_reminder_email(self, user, equipment, is_overdue=False):
        subject = '【校准提醒】设备校准到期提醒' if not is_overdue else '【校准过期】设备校准已过期提醒'
        
        return self.send_email(
            to=user.email,
            subject=subject,
            template='email/calibration_reminder',
            user=user,
            equipment=equipment,
            is_overdue=is_overdue
        )
    
    def send_task_reminder_email(self, user, task_type, task_count):
        subject = f'【待办提醒】您有{task_count}个待处理任务'
        
        return self.send_email(
            to=user.email,
            subject=subject,
            template='email/task_reminder',
            user=user,
            task_type=task_type,
            task_count=task_count
        )
    
    def send_approval_notification_email(self, user, approval_type, item, is_approved, comments=None):
        subject_map = {
            'report': '【报告审核】分析报告审核结果通知',
            'budget': '【预算审批】采购申请审批结果通知',
            'equipment': '【设备预约】设备预约审批结果通知'
        }
        
        subject = subject_map.get(approval_type, '【审批通知】审批结果通知')
        
        return self.send_email(
            to=user.email,
            subject=subject,
            template='email/approval_notification',
            user=user,
            approval_type=approval_type,
            item=item,
            is_approved=is_approved,
            comments=comments
        )


email_service = EmailService()
