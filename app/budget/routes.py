from datetime import datetime
from flask import render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app.budget import budget
from app import db
from app.models import Budget, BudgetConsumption, MonitoringPoint, User


@budget.route('/')
@login_required
def index():
    budgets = Budget.query.order_by(Budget.year.desc()).all()
    return render_template('budget/index.html', budgets=budgets)


@budget.route('/create', methods=['GET', 'POST'])
@login_required
def create_budget():
    if not current_user.has_role('admin'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('budget.index'))
    
    if request.method == 'POST':
        monitoring_point_id = request.form.get('monitoring_point_id')
        year = request.form.get('year')
        
        existing_budget = Budget.query.filter_by(
            monitoring_point_id=monitoring_point_id,
            year=year
        ).first()
        
        if existing_budget:
            flash('该监测点当年预算已存在', 'danger')
            return redirect(url_for('budget.create_budget'))
        
        budget_record = Budget(
            monitoring_point_id=monitoring_point_id,
            year=int(year),
            total_budget=float(request.form.get('total_budget', 0)),
            reagents_budget=float(request.form.get('reagents_budget', 0)),
            consumables_budget=float(request.form.get('consumables_budget', 0)),
            equipment_budget=float(request.form.get('equipment_budget', 0))
        )
        db.session.add(budget_record)
        db.session.commit()
        
        flash('预算创建成功', 'success')
        return redirect(url_for('budget.view_budget', budget_id=budget_record.id))
    
    monitoring_points = MonitoringPoint.query.all()
    return render_template('budget/create_budget.html', 
                         monitoring_points=monitoring_points,
                         current_year=datetime.now().year)


@budget.route('/<int:budget_id>')
@login_required
def view_budget(budget_id):
    budget_record = Budget.query.get_or_404(budget_id)
    consumptions = BudgetConsumption.query.filter_by(
        budget_id=budget_id
    ).order_by(BudgetConsumption.created_at.desc()).all()
    
    return render_template('budget/view_budget.html', 
                         budget=budget_record,
                         consumptions=consumptions)


@budget.route('/consumption/create', methods=['GET', 'POST'])
@login_required
def create_consumption():
    if request.method == 'POST':
        budget_id = request.form.get('budget_id')
        item_type = request.form.get('item_type')
        quantity = int(request.form.get('quantity', 1))
        unit_price = float(request.form.get('unit_price', 0))
        amount = quantity * unit_price
        
        budget_record = Budget.query.get(budget_id)
        if not budget_record:
            flash('预算不存在', 'danger')
            return redirect(url_for('budget.create_consumption'))
        
        if item_type == 'reagent':
            remaining = budget_record.remaining_reagents
            frozen = budget_record.frozen_reagents
            available = remaining - frozen
            if amount > available:
                flash(f'试剂预算不足！剩余额度：{available:.2f}，申请金额：{amount:.2f}', 'danger')
                return redirect(url_for('budget.create_consumption'))
        elif item_type == 'consumable':
            remaining = budget_record.remaining_consumables
            frozen = budget_record.frozen_consumables
            available = remaining - frozen
            if amount > available:
                flash(f'耗材预算不足！剩余额度：{available:.2f}，申请金额：{amount:.2f}', 'danger')
                return redirect(url_for('budget.create_consumption'))
        
        consumption = BudgetConsumption(
            budget_id=budget_id,
            item_type=item_type,
            item_name=request.form.get('item_name'),
            quantity=quantity,
            unit_price=unit_price,
            amount=amount,
            purpose=request.form.get('purpose'),
            requester_id=current_user.id,
            status='frozen'
        )
        db.session.add(consumption)
        db.session.commit()
        
        flash(f'采购申请已提交，预算已冻结 {amount:.2f} 元', 'success')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption.id))
    
    budgets = Budget.query.all()
    return render_template('budget/create_consumption.html', budgets=budgets)


@budget.route('/consumption/<int:consumption_id>')
@login_required
def view_consumption(consumption_id):
    consumption = BudgetConsumption.query.get_or_404(consumption_id)
    return render_template('budget/view_consumption.html', consumption=consumption)


@budget.route('/consumption/<int:consumption_id>/approve', methods=['POST'])
@login_required
def approve_consumption(consumption_id):
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    consumption = BudgetConsumption.query.get_or_404(consumption_id)
    
    if consumption.status != 'frozen':
        flash('只有冻结状态的申请可以审批', 'danger')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    budget_record = Budget.query.get(consumption.budget_id)
    if budget_record:
        if consumption.item_type == 'reagent':
            if consumption.amount > budget_record.remaining_reagents:
                flash('试剂预算不足，无法批准', 'danger')
                return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
        elif consumption.item_type == 'consumable':
            if consumption.amount > budget_record.remaining_consumables:
                flash('耗材预算不足，无法批准', 'danger')
                return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    consumption.status = 'approved'
    consumption.approved_by_id = current_user.id
    consumption.approved_at = datetime.now()
    db.session.commit()
    
    flash('采购申请已批准', 'success')
    return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))


@budget.route('/consumption/<int:consumption_id>/reject', methods=['POST'])
@login_required
def reject_consumption(consumption_id):
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    consumption = BudgetConsumption.query.get_or_404(consumption_id)
    
    if consumption.status != 'frozen':
        flash('只有冻结状态的申请可以拒绝', 'danger')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    consumption.status = 'rejected'
    consumption.approved_by_id = current_user.id
    consumption.approved_at = datetime.now()
    db.session.commit()
    
    flash('采购申请已拒绝，预算已释放', 'success')
    return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))


@budget.route('/consumption/<int:consumption_id>/release', methods=['POST'])
@login_required
def release_consumption(consumption_id):
    consumption = BudgetConsumption.query.get_or_404(consumption_id)
    
    if consumption.requester_id != current_user.id and not current_user.has_role('admin'):
        flash('只有申请人或管理员可以取消申请', 'danger')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    if consumption.status != 'frozen':
        flash('只有冻结状态的申请可以取消', 'danger')
        return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    consumption.status = 'released'
    db.session.commit()
    
    flash('申请已取消，预算已释放', 'success')
    return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))


@budget.route('/pending-approvals')
@login_required
def pending_approvals():
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限查看此页面', 'danger')
        return redirect(url_for('budget.index'))
    
    pending = BudgetConsumption.query.filter_by(
        status='frozen'
    ).order_by(BudgetConsumption.created_at.desc()).all()
    
    return render_template('budget/pending_approvals.html', consumptions=pending)


@budget.route('/my-requests')
@login_required
def my_requests():
    consumptions = BudgetConsumption.query.filter_by(
        requester_id=current_user.id
    ).order_by(BudgetConsumption.created_at.desc()).all()
    
    return render_template('budget/my_requests.html', consumptions=consumptions)
