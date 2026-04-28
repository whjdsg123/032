# 环保监测管理系统

一个基于Python Flask的环保全流程管理系统，支持环境数据从采样、检测、分析到报告生成的线上流转与监测档案归集。

## 功能特性

### 1. 环境数据管理
- **采样管理**：创建采样记录，关联监测点和采样人员
- **检测管理**：录入检测数据，自动标记异常/超标数据
- **分析报告**：生成分析报告，支持结论和建议
- **档案归档**：报告审核通过后进行档案归集管理

### 2. 监测经费预算管控
- **预算创建**：按监测点创建年度预算，分为试剂、耗材、设备预算
- **预算冻结**：采购申请提交时自动冻结对应预算
- **余额校验**：领用时比对剩余额度，超支禁止采购
- **审批流程**：支持冻结、批准、拒绝、释放四种状态

### 3. 监测成果认领与审核
- **自动查重**：提交报告时自动检测相似报告
- **任务认领**：环保工程师认领审核任务
- **审核流程**：支持批准/拒绝操作，填写审核意见
- **通知推送**：审核结果自动通知提交人

### 4. 采样设备预约
- **分级权限**：工程师自动批准，技术员需管理员审批
- **扫码开机**：使用前扫码验证设备身份
- **使用记录**：自动记录使用时长与校准状态
- **校准提醒**：设备校准到期自动提醒

### 5. 消息通知与待办提醒
- **超标预警**：检测数据超标时自动推送预警
- **任务提醒**：待审核报告、待审批采购、待审批预约
- **校准通知**：设备校准到期提醒
- **站内信**：支持已读/未读状态管理

## 技术栈

- **后端框架**: Flask 3.0
- **ORM**: SQLAlchemy 2.0
- **认证**: Flask-Login
- **数据库迁移**: Flask-Migrate
- **数据库**: SQLite (可切换至 PostgreSQL/MySQL)

## 安装与运行

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 初始化数据库

```bash
python
>>> from run import app, db
>>> with app.app_context():
...     db.create_all()
>>> exit()
```

或使用Flask CLI：

```bash
flask --app run initdb
```

### 3. 运行应用

```bash
python run.py
```

应用将在 `http://localhost:5000` 启动

### 默认用户

- 管理员: `admin` / `admin123`
- 工程师: `engineer` / `engineer123`
- 技术员: `technician` / `technician123`

## 项目结构

```
env_monitor_system/
├── app/
│   ├── __init__.py          # 应用初始化
│   ├── models.py            # 数据模型
│   ├── main/                # 主模块（首页、仪表板）
│   ├── auth/                # 认证模块（登录、注册、个人中心）
│   ├── monitoring/          # 环境监测模块（采样、检测、报告、归档）
│   ├── budget/              # 预算管理模块
│   ├── review/              # 审核模块
│   ├── equipment/           # 设备管理模块
│   └── notification/        # 通知模块
├── config.py                # 配置文件
├── run.py                   # 应用入口
├── requirements.txt         # 依赖列表
└── README.md                # 项目说明
```

## 数据模型

### 核心实体

- **User**: 用户表（技术员、工程师、管理员三种角色）
- **MonitoringPoint**: 监测点
- **Sample**: 采样记录
- **Test**: 检测数据
- **AnalysisReport**: 分析报告
- **Archive**: 归档记录
- **Budget**: 预算
- **BudgetConsumption**: 预算消耗记录
- **Equipment**: 设备
- **EquipmentBooking**: 设备预约
- **EquipmentUsageLog**: 设备使用记录
- **Notification**: 通知
- **AlertThreshold**: 预警阈值
- **DuplicateCheck**: 查重记录

## 权限说明

| 角色 | 权限 |
|------|------|
| 技术员 (technician) | 创建采样、录入检测、提交报告、预约设备（需审批）、申请采购（需审批） |
| 工程师 (engineer) | 技术员权限 + 审核报告、审批预算、审批设备预约、自动批准预约 |
| 管理员 (admin) | 全部权限 + 管理用户、管理监测点、管理设备、管理预算 |

## 配置说明

在 `config.py` 中可以配置：

- `SECRET_KEY`: Flask 密钥
- `SQLALCHEMY_DATABASE_URI`: 数据库连接
- `MAIL_SERVER`: 邮件服务器（用于邮件通知）
- `UPLOAD_FOLDER`: 上传文件目录

## 许可证

MIT License
