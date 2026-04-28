from datetime import datetime
import uuid
from flask import render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app.review import review
from app import db
from app.models import (
    AnalysisReport, DuplicateCheck, Test, Sample, 
    MonitoringPoint, User, Notification, Archive
)


@review.route('/')
@login_required
def index():
    if current_user.has_role('engineer') or current_user.has_role('admin'):
        pending_reports = AnalysisReport.query.filter(
            AnalysisReport.status.in_(['submitted', 'reviewing'])
        ).order_by(AnalysisReport.submitted_at.desc()).all()
        
        return render_template('review/index.html', 
                             pending_reports=pending_reports,
                             is_reviewer=True)
    else:
        my_reports = AnalysisReport.query.filter_by(
            analyst_id=current_user.id
        ).order_by(AnalysisReport.created_at.desc()).all()
        
        return render_template('review/index.html', 
                             my_reports=my_reports,
                             is_reviewer=False)


@review.route('/reports/<int:report_id>/claim', methods=['POST'])
@login_required
def claim_report(report_id):
    if not current_user.has_role('engineer') and not current_user.has_role('admin'):
        flash('您没有权限认领审核任务', 'danger')
        return redirect(url_for('review.index'))
    
    report = AnalysisReport.query.get_or_404(report_id)
    
    if report.status != 'submitted':
        flash('只有已提交状态的报告可以认领', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    if report.reviewer_id and report.reviewer_id != current_user.id:
        flash('该报告已被其他工程师认领', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    report.status = 'reviewing'
    report.reviewer_id = current_user.id
    db.session.commit()
    
    notification = Notification(
        user_id=report.analyst_id,
        type='approval',
        title='您的报告已被工程师认领',
        message=f'报告 {report.report_code} 已被工程师 {current_user.username} 认领，正在审核中。',
        related_type='report',
        related_id=report.id,
        priority='normal'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('报告认领成功，请开始审核', 'success')
    return redirect(url_for('review.view_report_for_review', report_id=report_id))


@review.route('/reports/<int:report_id>/review')
@login_required
def view_report_for_review(report_id):
    report = AnalysisReport.query.get_or_404(report_id)
    sample = Sample.query.get(report.sample_id)
    tests = Test.query.filter_by(sample_id=sample.id).all()
    duplicate_checks = DuplicateCheck.query.filter_by(report_id=report_id).all()
    
    if sample.monitoring_point_id:
        monitoring_point = MonitoringPoint.query.get(sample.monitoring_point_id)
    else:
        monitoring_point = None
    
    return render_template('review/review_report.html', 
                         report=report, 
                         sample=sample,
                         tests=tests,
                         monitoring_point=monitoring_point,
                         duplicate_checks=duplicate_checks)


@review.route('/reports/<int:report_id>/approve', methods=['POST'])
@login_required
def approve_report(report_id):
    if not current_user.has_role('engineer') and not current_user.has_role('admin'):
        flash('您没有权限审核报告', 'danger')
        return redirect(url_for('review.index'))
    
    report = AnalysisReport.query.get_or_404(report_id)
    
    if report.status != 'reviewing':
        flash('只有审核中状态的报告可以批准', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    if report.reviewer_id != current_user.id and not current_user.has_role('admin'):
        flash('您不是该报告的认领审核人', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    review_comments = request.form.get('review_comments', '')
    
    report.status = 'approved'
    report.review_comments = review_comments
    report.reviewed_at = datetime.now()
    db.session.commit()
    
    existing_archive = Archive.query.filter_by(report_id=report.id).first()
    
    if not existing_archive:
        archive_code = f'ARC-{datetime.now().strftime("%Y%m%d")}-{uuid.uuid4().hex[:6].upper()}'
        
        archive = Archive(
            archive_code=archive_code,
            report_id=report.id,
            sample_id=report.sample_id,
            archive_type='full',
            storage_location='系统自动归档',
            archivist_id=current_user.id,
            retention_period=5
        )
        db.session.add(archive)
        
        sample = Sample.query.get(report.sample_id)
        if sample:
            sample.status = 'archived'
        
        db.session.commit()
    
    notification = Notification(
        user_id=report.analyst_id,
        type='approval',
        title='您的报告已通过审核并自动归档',
        message=f'报告 {report.report_code} 已通过审核并自动归档。'
               f'{"审核意见：" + review_comments if review_comments else ""}',
        related_type='report',
        related_id=report.id,
        priority='normal'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash_message = '报告审核通过并已自动归档'
    if not existing_archive:
        flash_message += f'，归档编号：{archive_code}'
    flash(flash_message, 'success')
    return redirect(url_for('review.index'))


@review.route('/reports/<int:report_id>/reject', methods=['POST'])
@login_required
def reject_report(report_id):
    if not current_user.has_role('engineer') and not current_user.has_role('admin'):
        flash('您没有权限审核报告', 'danger')
        return redirect(url_for('review.index'))
    
    report = AnalysisReport.query.get_or_404(report_id)
    
    if report.status != 'reviewing':
        flash('只有审核中状态的报告可以拒绝', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    if report.reviewer_id != current_user.id and not current_user.has_role('admin'):
        flash('您不是该报告的认领审核人', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    review_comments = request.form.get('review_comments', '')
    
    if not review_comments:
        flash('拒绝报告时必须填写审核意见', 'danger')
        return redirect(url_for('review.view_report_for_review', report_id=report_id))
    
    report.status = 'rejected'
    report.review_comments = review_comments
    report.reviewed_at = datetime.now()
    db.session.commit()
    
    notification = Notification(
        user_id=report.analyst_id,
        type='alert',
        title='您的报告未通过审核',
        message=f'报告 {report.report_code} 未通过审核。审核意见：{review_comments}',
        related_type='report',
        related_id=report.id,
        priority='high'
    )
    db.session.add(notification)
    db.session.commit()
    
    flash('报告审核拒绝，已通知提交人', 'warning')
    return redirect(url_for('review.index'))


@review.route('/reports/<int:report_id>/recheck-duplicate', methods=['POST'])
@login_required
def recheck_duplicate(report_id):
    if not current_user.has_role('engineer') and not current_user.has_role('admin'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('review.index'))
    
    report = AnalysisReport.query.get_or_404(report_id)
    
    check_result, similar_reports = check_for_duplicates(report)
    
    duplicate_check = DuplicateCheck(
        report_id=report_id,
        check_result=check_result,
        notes=f'人工触发查重完成，发现 {len(similar_reports)} 个相似报告'
    )
    
    if similar_reports:
        duplicate_check.similar_report_id = similar_reports[0].id
        duplicate_check.similarity_score = 0.85
    
    db.session.add(duplicate_check)
    db.session.commit()
    
    if check_result == 'similar':
        flash(f'查重完成，发现 {len(similar_reports)} 个相似报告', 'warning')
    else:
        flash('查重完成，未发现相似报告', 'success')
    
    return redirect(url_for('review.view_report_for_review', report_id=report_id))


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


@review.route('/my-claimed')
@login_required
def my_claimed_reports():
    if not current_user.has_role('engineer') and not current_user.has_role('admin'):
        flash('您没有权限查看此页面', 'danger')
        return redirect(url_for('review.index'))
    
    reports = AnalysisReport.query.filter_by(
        reviewer_id=current_user.id
    ).order_by(AnalysisReport.submitted_at.desc()).all()
    
    return render_template('review/my_claimed.html', reports=reports)


@review.route('/abnormal-reports')
@login_required
def abnormal_reports():
    reports = AnalysisReport.query.filter_by(
        has_abnormal_data=True
    ).order_by(AnalysisReport.created_at.desc()).all()
    
    return render_template('review/abnormal_reports.html', reports=reports)
