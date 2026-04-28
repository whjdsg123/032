from datetime import datetime
from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app.monitoring import monitoring
from app import db
from app.models import (
    Sample, MonitoringPoint, Test, AnalysisReport, Archive,
    DuplicateCheck, User
)
import uuid


def generate_sample_code():
    return f"SMP-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


def generate_report_code():
    return f"RPT-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


@monitoring.route('/points')
@login_required
def monitoring_points():
    points = MonitoringPoint.query.all()
    return render_template('monitoring/points.html', points=points)


@monitoring.route('/points/create', methods=['GET', 'POST'])
@login_required
def create_monitoring_point():
    if not current_user.has_role('admin'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('monitoring.monitoring_points'))
    
    if request.method == 'POST':
        point = MonitoringPoint(
            name=request.form.get('name'),
            location=request.form.get('location'),
            description=request.form.get('description'),
            type=request.form.get('type')
        )
        db.session.add(point)
        db.session.commit()
        flash('监测点创建成功', 'success')
        return redirect(url_for('monitoring.monitoring_points'))
    
    return render_template('monitoring/create_point.html')


@monitoring.route('/points/<int:point_id>')
@login_required
def view_monitoring_point(point_id):
    point = MonitoringPoint.query.get_or_404(point_id)
    recent_samples = Sample.query.filter_by(
        monitoring_point_id=point_id
    ).order_by(Sample.created_at.desc()).limit(10).all()
    
    return render_template('monitoring/view_point.html', 
                         point=point, 
                         recent_samples=recent_samples)


@monitoring.route('/samples')
@login_required
def samples():
    samples = Sample.query.order_by(Sample.created_at.desc()).all()
    return render_template('monitoring/samples.html', samples=samples)


@monitoring.route('/samples/create', methods=['GET', 'POST'])
@login_required
def create_sample():
    if request.method == 'POST':
        sample = Sample(
            sample_code=generate_sample_code(),
            monitoring_point_id=request.form.get('monitoring_point_id'),
            collector_id=current_user.id,
            sample_type=request.form.get('sample_type'),
            collection_time=datetime.now(),
            collection_location=request.form.get('collection_location'),
            notes=request.form.get('notes')
        )
        db.session.add(sample)
        db.session.commit()
        flash('采样记录创建成功', 'success')
        return redirect(url_for('monitoring.view_sample', sample_id=sample.id))
    
    monitoring_points = MonitoringPoint.query.all()
    return render_template('monitoring/create_sample.html', 
                         monitoring_points=monitoring_points)


@monitoring.route('/samples/<int:sample_id>')
@login_required
def view_sample(sample_id):
    sample = Sample.query.get_or_404(sample_id)
    tests = Test.query.filter_by(sample_id=sample_id).all()
    return render_template('monitoring/view_sample.html', 
                         sample=sample, tests=tests)


@monitoring.route('/samples/<int:sample_id>/test', methods=['GET', 'POST'])
@login_required
def create_test(sample_id):
    sample = Sample.query.get_or_404(sample_id)
    
    if request.method == 'POST':
        test = Test(
            sample_id=sample_id,
            test_item=request.form.get('test_item'),
            test_method=request.form.get('test_method'),
            test_value=float(request.form.get('test_value')),
            unit=request.form.get('unit'),
            standard_value=float(request.form.get('standard_value', 0)),
            tester_id=current_user.id,
            test_time=datetime.now()
        )
        
        test_value = float(request.form.get('test_value'))
        standard_value = float(request.form.get('standard_value', 0))
        test.is_abnormal = test_value > standard_value if standard_value > 0 else False
        
        db.session.add(test)
        sample.status = 'testing'
        db.session.commit()
        
        if test.is_abnormal:
            flash(f'检测项目 {test.test_item} 数据异常！值为 {test.test_value} {test.unit}，标准值为 {test.standard_value} {test.unit}', 'warning')
        else:
            flash('检测数据录入成功', 'success')
        
        return redirect(url_for('monitoring.view_sample', sample_id=sample_id))
    
    return render_template('monitoring/create_test.html', sample=sample)


@monitoring.route('/samples/<int:sample_id>/analyze', methods=['GET', 'POST'])
@login_required
def create_analysis(sample_id):
    sample = Sample.query.get_or_404(sample_id)
    tests = Test.query.filter_by(sample_id=sample_id).all()
    
    if request.method == 'POST':
        report = AnalysisReport(
            report_code=generate_report_code(),
            sample_id=sample_id,
            analyst_id=current_user.id,
            report_content=request.form.get('report_content'),
            conclusion=request.form.get('conclusion'),
            recommendations=request.form.get('recommendations'),
            has_abnormal_data=any(t.is_abnormal for t in tests),
            status='draft'
        )
        db.session.add(report)
        sample.status = 'analyzed'
        db.session.commit()
        
        flash('分析报告创建成功', 'success')
        return redirect(url_for('monitoring.view_report', report_id=report.id))
    
    return render_template('monitoring/create_analysis.html', 
                         sample=sample, tests=tests)


@monitoring.route('/reports')
@login_required
def reports():
    reports = AnalysisReport.query.order_by(AnalysisReport.created_at.desc()).all()
    return render_template('monitoring/reports.html', reports=reports)


@monitoring.route('/reports/<int:report_id>')
@login_required
def view_report(report_id):
    report = AnalysisReport.query.get_or_404(report_id)
    sample = Sample.query.get(report.sample_id)
    tests = Test.query.filter_by(sample_id=sample.id).all()
    duplicate_checks = DuplicateCheck.query.filter_by(report_id=report_id).all()
    
    return render_template('monitoring/view_report.html', 
                         report=report, sample=sample, 
                         tests=tests, duplicate_checks=duplicate_checks)


@monitoring.route('/reports/<int:report_id>/check-duplicate', methods=['GET', 'POST'])
@login_required
def check_report_duplicate(report_id):
    report = AnalysisReport.query.get_or_404(report_id)
    
    if report.analyst_id != current_user.id and not current_user.has_role('admin'):
        flash('您没有权限操作此报告', 'danger')
        return redirect(url_for('monitoring.view_report', report_id=report_id))
    
    if request.method == 'POST':
        check_result, similar_reports = check_for_duplicates(report)
        
        duplicate_check = DuplicateCheck(
            report_id=report_id,
            check_result=check_result,
            notes=f'自动查重完成，发现 {len(similar_reports)} 个相似报告'
        )
        
        if similar_reports:
            duplicate_check.similar_report_id = similar_reports[0].id
            duplicate_check.similarity_score = calculate_similarity(
                similar_reports[0].report_content or '',
                report.report_content or ''
            )
        
        db.session.add(duplicate_check)
        report.duplicate_check_status = 'checked'
        db.session.commit()
        
        if check_result == 'similar':
            flash(f'查重完成，检测到 {len(similar_reports)} 个相似报告，请确认后再提交', 'warning')
        else:
            flash('查重完成，未发现相似报告', 'success')
        
        return redirect(url_for('monitoring.view_report', report_id=report_id))
    
    return render_template('monitoring/check_duplicate.html', report=report)


@monitoring.route('/reports/<int:report_id>/confirm-duplicate', methods=['POST'])
@login_required
def confirm_duplicate(report_id):
    report = AnalysisReport.query.get_or_404(report_id)
    
    if report.analyst_id != current_user.id and not current_user.has_role('admin'):
        flash('您没有权限操作此报告', 'danger')
        return redirect(url_for('monitoring.view_report', report_id=report_id))
    
    if report.duplicate_check_status != 'checked':
        flash('请先进行查重检查', 'danger')
        return redirect(url_for('monitoring.view_report', report_id=report_id))
    
    confirm_action = request.form.get('confirm_action')
    notes = request.form.get('notes', '')
    
    if confirm_action == 'proceed':
        report.duplicate_check_status = 'confirmed'
        if notes:
            latest_check = DuplicateCheck.query.filter_by(
                report_id=report_id
            ).order_by(DuplicateCheck.checked_at.desc()).first()
            if latest_check:
                latest_check.notes = f'{latest_check.notes}。提交人说明：{notes}'
        
        db.session.commit()
        flash('已确认查重结果，可以提交报告', 'success')
    else:
        flash('已取消提交', 'info')
    
    return redirect(url_for('monitoring.view_report', report_id=report_id))


@monitoring.route('/reports/<int:report_id>/submit', methods=['POST'])
@login_required
def submit_report(report_id):
    report = AnalysisReport.query.get_or_404(report_id)
    
    if report.status != 'draft':
        flash('只有草稿状态的报告可以提交', 'danger')
        return redirect(url_for('monitoring.view_report', report_id=report_id))
    
    if report.duplicate_check_status != 'confirmed':
        flash('请先完成查重检查并确认结果后再提交', 'danger')
        return redirect(url_for('monitoring.check_report_duplicate', report_id=report_id))
    
    check_result, similar_reports = check_for_duplicates(report)
    
    report.status = 'submitted'
    report.submitted_at = datetime.now()
    db.session.commit()
    
    if check_result == 'similar':
        flash(f'报告已提交，但检测到 {len(similar_reports)} 个相似报告，请工程师审核', 'warning')
    else:
        flash('报告已提交审核', 'success')
    
    return redirect(url_for('monitoring.view_report', report_id=report_id))


def check_for_duplicates(report):
    existing_reports = AnalysisReport.query.filter(
        AnalysisReport.id != report.id,
        AnalysisReport.sample_id == report.sample_id,
        AnalysisReport.has_abnormal_data == True
    ).all()
    
    similar_reports = []
    for existing in existing_reports:
        if existing.report_content and report.report_content:
            similarity = calculate_similarity(existing.report_content, report.report_content)
            if similarity > 0.7:
                similar_reports.append(existing)
    
    if len(similar_reports) > 0:
        return 'similar', similar_reports
    return 'clear', []


def calculate_similarity(text1, text2):
    if not text1 or not text2:
        return 0.0
    
    words1 = set(text1.lower().split())
    words2 = set(text2.lower().split())
    
    if not words1 or not words2:
        return 0.0
    
    common_words = words1.intersection(words2)
    all_words = words1.union(words2)
    
    return len(common_words) / len(all_words)


@monitoring.route('/archives')
@login_required
def archives():
    archives = Archive.query.order_by(Archive.archived_at.desc()).all()
    return render_template('monitoring/archives.html', archives=archives)


@monitoring.route('/archives/create', methods=['GET', 'POST'])
@login_required
def create_archive():
    if request.method == 'POST':
        report_id = request.form.get('report_id')
        sample_id = request.form.get('sample_id')
        
        report = AnalysisReport.query.get(report_id)
        if report:
            archive_code = f'ARC-{datetime.now().strftime("%Y%m%d")}-{uuid.uuid4().hex[:6].upper()}'
            archive = Archive(
                archive_code=archive_code,
                report_id=report_id,
                sample_id=sample_id,
                archive_type=request.form.get('archive_type', 'full'),
                storage_location=request.form.get('storage_location'),
                archivist_id=current_user.id,
                retention_period=int(request.form.get('retention_period', 5))
            )
            db.session.add(archive)
            
            if sample_id:
                sample = Sample.query.get(sample_id)
                if sample:
                    sample.status = 'archived'
            
            db.session.commit()
            flash('档案归档成功', 'success')
            return redirect(url_for('monitoring.archives'))
        else:
            flash('报告不存在', 'danger')
    
    reports = AnalysisReport.query.filter_by(status='approved').all()
    samples = Sample.query.filter(Sample.status != 'archived').all()
    
    return render_template('monitoring/create_archive.html', 
                         reports=reports, samples=samples)


@monitoring.route('/archives/<int:archive_id>')
@login_required
def view_archive(archive_id):
    archive = Archive.query.get_or_404(archive_id)
    return render_template('monitoring/view_archive.html', archive=archive)
