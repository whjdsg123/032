from datetime import datetime
from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app.budget import budget
from app import db
from app.models import (
    Budget, BudgetConsumption, MonitoringPoint, User,
    InventoryItem, InventoryTransaction, Notification
)
import uuid


def generate_reference_number():
    return f"TRX-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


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


@budget.route('/inventory')
@login_required
def inventory_list():
    items = InventoryItem.query.order_by(InventoryItem.type, InventoryItem.name).all()
    
    low_stock_items = [item for item in items if item.is_low_stock]
    out_of_stock_items = [item for item in items if item.is_out_of_stock]
    
    return render_template('budget/inventory_list.html',
                         items=items,
                         low_stock_items=low_stock_items,
                         out_of_stock_items=out_of_stock_items)


@budget.route('/inventory/create', methods=['GET', 'POST'])
@login_required
def create_inventory_item():
    if not current_user.has_role('admin'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('budget.inventory_list'))
    
    if request.method == 'POST':
        item_code = request.form.get('item_code')
        
        existing = InventoryItem.query.filter_by(item_code=item_code).first()
        if existing:
            flash('物品编码已存在', 'danger')
            return redirect(url_for('budget.create_inventory_item'))
        
        item = InventoryItem(
            item_code=item_code,
            name=request.form.get('name'),
            type=request.form.get('type'),
            category=request.form.get('category'),
            unit=request.form.get('unit'),
            unit_price=float(request.form.get('unit_price', 0)),
            current_quantity=int(request.form.get('current_quantity', 0)),
            min_quantity=int(request.form.get('min_quantity', 10)),
            max_quantity=int(request.form.get('max_quantity', 100)),
            location=request.form.get('location'),
            supplier=request.form.get('supplier'),
            description=request.form.get('description')
        )
        db.session.add(item)
        
        if item.current_quantity > 0:
            transaction = InventoryTransaction(
                item_id=item.id,
                transaction_type='in',
                quantity=item.current_quantity,
                previous_quantity=0,
                new_quantity=item.current_quantity,
                unit_price=item.unit_price,
                total_amount=item.current_quantity * item.unit_price,
                purpose='初始库存录入',
                user_id=current_user.id,
                reference_number=generate_reference_number()
            )
            db.session.add(transaction)
        
        db.session.commit()
        
        flash('库存物品创建成功', 'success')
        return redirect(url_for('budget.view_inventory_item', item_id=item.id))
    
    return render_template('budget/create_inventory_item.html')


@budget.route('/inventory/<int:item_id>')
@login_required
def view_inventory_item(item_id):
    item = InventoryItem.query.get_or_404(item_id)
    transactions = InventoryTransaction.query.filter_by(
        item_id=item_id
    ).order_by(InventoryTransaction.created_at.desc()).limit(20).all()
    
    return render_template('budget/view_inventory_item.html',
                         item=item,
                         transactions=transactions)


@budget.route('/inventory/<int:item_id>/adjust', methods=['GET', 'POST'])
@login_required
def adjust_inventory(item_id):
    if not current_user.has_role('admin') and not current_user.has_role('engineer'):
        flash('您没有权限执行此操作', 'danger')
        return redirect(url_for('budget.inventory_list'))
    
    item = InventoryItem.query.get_or_404(item_id)
    
    if request.method == 'POST':
        adjust_type = request.form.get('adjust_type')
        quantity = int(request.form.get('quantity', 0))
        purpose = request.form.get('purpose')
        
        if quantity <= 0:
            flash('调整数量必须大于0', 'danger')
            return redirect(url_for('budget.adjust_inventory', item_id=item_id))
        
        previous_quantity = item.current_quantity
        
        if adjust_type == 'in':
            new_quantity = previous_quantity + quantity
        elif adjust_type == 'out':
            if quantity > previous_quantity:
                flash('出库数量不能大于当前库存', 'danger')
                return redirect(url_for('budget.adjust_inventory', item_id=item_id))
            new_quantity = previous_quantity - quantity
        else:
            new_quantity = quantity
        
        item.current_quantity = new_quantity
        
        transaction = InventoryTransaction(
            item_id=item.id,
            transaction_type=adjust_type if adjust_type in ['in', 'out'] else 'adjust',
            quantity=quantity,
            previous_quantity=previous_quantity,
            new_quantity=new_quantity,
            unit_price=item.unit_price,
            total_amount=quantity * item.unit_price,
            purpose=purpose,
            user_id=current_user.id,
            reference_number=generate_reference_number()
        )
        db.session.add(transaction)
        db.session.commit()
        
        if item.is_low_stock:
            admins = User.query.filter(User.role.in_(['admin', 'engineer'])).all()
            for admin in admins:
                notification = Notification(
                    user_id=admin.id,
                    type='reminder',
                    title='库存预警',
                    message=f'物品 {item.name} ({item.item_code}) 库存不足，当前数量：{item.current_quantity} {item.unit}，最小库存：{item.min_quantity} {item.unit}',
                    related_type='inventory',
                    related_id=item.id,
                    priority='high'
                )
                db.session.add(notification)
            db.session.commit()
        
        flash('库存调整成功', 'success')
        return redirect(url_for('budget.view_inventory_item', item_id=item.id))
    
    return render_template('budget/adjust_inventory.html', item=item)


@budget.route('/consumption/create', methods=['GET', 'POST'])
@login_required
def create_consumption():
    if request.method == 'POST':
        budget_id = request.form.get('budget_id')
        item_type = request.form.get('item_type')
        item_name = request.form.get('item_name')
        quantity = int(request.form.get('quantity', 1))
        unit_price = float(request.form.get('unit_price', 0))
        amount = quantity * unit_price
        use_existing_inventory = request.form.get('use_existing_inventory') == 'on'
        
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
        
        if use_existing_inventory:
            matching_items = InventoryItem.query.filter(
                InventoryItem.name.like(f'%{item_name}%'),
                InventoryItem.type == item_type
            ).all()
            
            if matching_items:
                total_available = sum(item.current_quantity for item in matching_items)
                if total_available >= quantity:
                    flash(f'检测到库存中有 {total_available} 个该物品，建议优先使用现有库存。如需继续采购，请取消勾选"优先使用库存"选项。', 'warning')
                    return redirect(url_for('budget.create_consumption'))
        
        consumption = BudgetConsumption(
            budget_id=budget_id,
            item_type=item_type,
            item_name=item_name,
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
    inventory_items = InventoryItem.query.order_by(InventoryItem.name).all()
    
    return render_template('budget/create_consumption.html', 
                         budgets=budgets,
                         inventory_items=inventory_items)


@budget.route('/consumption/<int:consumption_id>')
@login_required
def view_consumption(consumption_id):
    consumption = BudgetConsumption.query.get_or_404(consumption_id)
    budget = Budget.query.get(consumption.budget_id)
    monitoring_point = MonitoringPoint.query.get(budget.monitoring_point_id) if budget else None
    
    matching_items = InventoryItem.query.filter(
        InventoryItem.name.like(f'%{consumption.item_name}%'),
        InventoryItem.type == consumption.item_type
    ).all()
    
    return render_template('budget/view_consumption.html', 
                         consumption=consumption,
                         budget=budget,
                         monitoring_point=monitoring_point,
                         matching_items=matching_items)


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
    
    budget = Budget.query.get(consumption.budget_id)
    if budget:
        if consumption.item_type == 'reagent':
            if consumption.amount > budget.remaining_reagents:
                flash('试剂预算不足，无法批准', 'danger')
                return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
        elif consumption.item_type == 'consumable':
            if consumption.amount > budget.remaining_consumables:
                flash('耗材预算不足，无法批准', 'danger')
                return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
    
    use_inventory = request.form.get('use_inventory') == 'on'
    
    if use_inventory:
        matching_items = InventoryItem.query.filter(
            InventoryItem.name.like(f'%{consumption.item_name}%'),
            InventoryItem.type == consumption.item_type
        ).all()
        
        total_available = sum(item.current_quantity for item in matching_items)
        
        if total_available < consumption.quantity:
            flash(f'库存不足！当前库存：{total_available}，申请数量：{consumption.quantity}', 'danger')
            return redirect(url_for('budget.view_consumption', consumption_id=consumption_id))
        
        remaining_quantity = consumption.quantity
        monitoring_point = MonitoringPoint.query.get(budget.monitoring_point_id) if budget else None
        
        for item in matching_items:
            if remaining_quantity <= 0:
                break
            
            take_quantity = min(item.current_quantity, remaining_quantity)
            previous_quantity = item.current_quantity
            new_quantity = previous_quantity - take_quantity
            
            item.current_quantity = new_quantity
            
            transaction = InventoryTransaction(
                item_id=item.id,
                transaction_type='out',
                quantity=take_quantity,
                previous_quantity=previous_quantity,
                new_quantity=new_quantity,
                unit_price=item.unit_price,
                total_amount=take_quantity * item.unit_price,
                purpose=consumption.purpose,
                monitoring_point_id=budget.monitoring_point_id if budget else None,
                user_id=current_user.id,
                budget_consumption_id=consumption.id,
                reference_number=generate_reference_number()
            )
            db.session.add(transaction)
            
            remaining_quantity -= take_quantity
            
            if item.is_low_stock:
                admins = User.query.filter(User.role.in_(['admin', 'engineer'])).all()
                for admin in admins:
                    notification = Notification(
                        user_id=admin.id,
                        type='reminder',
                        title='库存预警',
                        message=f'物品 {item.name} ({item.item_code}) 库存不足，当前数量：{item.current_quantity} {item.unit}',
                        related_type='inventory',
                        related_id=item.id,
                        priority='high'
                    )
                    db.session.add(notification)
        
        consumption.status = 'approved'
        consumption.approved_by_id = current_user.id
        consumption.approved_at = datetime.now()
        db.session.commit()
        
        flash(f'已从现有库存中出库 {consumption.quantity} 个物品，预算已释放', 'success')
    else:
        consumption.status = 'approved'
        consumption.approved_by_id = current_user.id
        consumption.approved_at = datetime.now()
        db.session.commit()
        
        flash('采购申请已批准，可安排采购', 'success')
    
    if consumption.requester_id:
        user = User.query.get(consumption.requester_id)
        if user:
            notification = Notification(
                user_id=user.id,
                type='approval',
                title='采购申请已批准',
                message=f'您的采购申请（{consumption.item_name}）已批准。{"已从库存出库" if use_inventory else "请安排采购"}',
                related_type='budget',
                related_id=consumption.id,
                priority='normal'
            )
            db.session.add(notification)
            db.session.commit()
    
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
    
    if consumption.requester_id:
        user = User.query.get(consumption.requester_id)
        if user:
            notification = Notification(
                user_id=user.id,
                type='alert',
                title='采购申请被拒绝',
                message=f'您的采购申请（{consumption.item_name}）已被拒绝。',
                related_type='budget',
                related_id=consumption.id,
                priority='high'
            )
            db.session.add(notification)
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


@budget.route('/api/check-inventory', methods=['POST'])
@login_required
def api_check_inventory():
    item_name = request.json.get('item_name', '')
    item_type = request.json.get('item_type', '')
    
    if not item_name:
        return jsonify({'error': '物品名称不能为空'}), 400
    
    items = InventoryItem.query.filter(
        InventoryItem.name.like(f'%{item_name}%'),
        InventoryItem.type == item_type if item_type else True
    ).all()
    
    result = {
        'total_available': sum(item.current_quantity for item in items),
        'items': [{
            'id': item.id,
            'name': item.name,
            'item_code': item.item_code,
            'current_quantity': item.current_quantity,
            'unit': item.unit,
            'unit_price': item.unit_price,
            'is_low_stock': item.is_low_stock
        } for item in items]
    }
    
    return jsonify(result)
