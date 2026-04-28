import os
from app import create_app, db
from app.models import (
    User, MonitoringPoint, Sample, Test, AnalysisReport,
    Budget, BudgetConsumption, Equipment, EquipmentBooking,
    Notification, Archive
)
from flask_migrate import Migrate

app = create_app(os.getenv('FLASK_CONFIG') or 'default')
migrate = Migrate(app, db)


@app.shell_context_processor
def make_shell_context():
    return dict(
        db=db,
        User=User,
        MonitoringPoint=MonitoringPoint,
        Sample=Sample,
        Test=Test,
        AnalysisReport=AnalysisReport,
        Budget=Budget,
        BudgetConsumption=BudgetConsumption,
        Equipment=Equipment,
        EquipmentBooking=EquipmentBooking,
        Notification=Notification,
        Archive=Archive
    )


@app.cli.command()
def initdb():
    db.create_all()
    print('数据库表已创建')
    
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username='admin',
            email='admin@example.com',
            role='admin',
            department='系统管理'
        )
        admin.password = 'admin123'
        db.session.add(admin)
        
        engineer = User(
            username='engineer',
            email='engineer@example.com',
            role='engineer',
            department='环境工程'
        )
        engineer.password = 'engineer123'
        db.session.add(engineer)
        
        technician = User(
            username='technician',
            email='technician@example.com',
            role='technician',
            department='监测技术'
        )
        technician.password = 'technician123'
        db.session.add(technician)
        
        db.session.commit()
        print('默认用户已创建：')
        print('  admin / admin123 (管理员)')
        print('  engineer / engineer123 (工程师)')
        print('  technician / technician123 (技术员)')


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
