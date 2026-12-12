from pydantic import BaseModel, ConfigDict, Field, model_validator


class Intake(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class DatasetInput(Intake):
    '规则管理员在数据集登记中核对数据集名称和来源系统，由负责人执行登记数据集。'
    field_1: str = Field(
        alias='数据集名称',
        min_length=1,
    )
    field_2: str = Field(
        alias='来源系统',
        min_length=1,
    )
    field_3: str = Field(
        alias='行数估计',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='格式类型',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class RuleInput(Intake):
    '规则管理员在校验规则中核对规则名称和校验类型，由负责人执行发布规则。'
    field_1: str = Field(
        alias='规则名称',
        min_length=1,
    )
    field_2: str = Field(
        alias='校验类型',
        min_length=1,
    )
    field_3: str = Field(
        alias='阈值参数',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='适用字段',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class RulesetInput(Intake):
    '规则管理员在规则集编排中核对规则集名称和包含规则，由负责人执行确认规则集。'
    field_1: str = Field(
        alias='规则集名称',
        min_length=1,
    )
    field_2: str = Field(
        alias='包含规则',
        min_length=1,
    )
    field_3: str = Field(
        alias='执行顺序',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='阻断策略',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class TaskInput(Intake):
    '规则管理员在校验任务中核对数据集编号和规则集编号，由负责人执行提交任务。'
    field_1: str = Field(
        alias='数据集编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='规则集编号',
        min_length=1,
    )
    field_3: str = Field(
        alias='提交时间',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='优先级',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class ClaimInput(Intake):
    '规则管理员在执行租约中核对任务编号和执行节点，由负责人执行确认租约。'
    field_1: str = Field(
        alias='任务编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='执行节点',
        min_length=1,
    )
    field_3: str = Field(
        alias='领取时刻',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='到期时刻',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class ReportInput(Intake):
    '规则管理员在校验报告中核对任务编号和校验行数，由负责人执行签收报告。'
    field_1: str = Field(
        alias='任务编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='校验行数',
        min_length=1,
    )
    field_3: str = Field(
        alias='通过行数',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='异常行数',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class ReportIntegerInput(Intake):
    """新登记方式：校验行数/通过行数/异常行数必须是可验证的非负整数。

    含义不明的值在入口即被拒绝（422），不会落成待校正记录，更不会默认为 0。
    旧客户端继续使用 ReportInput 的字符串字段契约。
    """
    field_1: str = Field(
        alias='任务编号',
        min_length=1,
    )
    field_2: int = Field(
        alias='校验行数_整数',
        ge=0,
    )
    field_3: int = Field(
        alias='通过行数_整数',
        ge=0,
    )
    field_4: int | None = Field(
        alias='异常行数_整数',
        default=None,
        ge=0,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )

    @model_validator(mode='after')
    def _check_row_consistency(self):
        if self.field_3 > self.field_2:
            raise ValueError('通过行数不能大于校验行数')
        if self.field_4 is not None and self.field_3 + self.field_4 != self.field_2:
            raise ValueError('通过行数与异常行数之和应等于校验行数')
        return self


class AnomalyInput(Intake):
    '规则管理员在异常明细中核对报告编号和行号，由负责人执行确认异常。'
    field_1: str = Field(
        alias='报告编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='行号',
        min_length=1,
    )
    field_3: str = Field(
        alias='字段名',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='异常原因',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class RetryInput(Intake):
    '规则管理员在重试策略中核对失败类型和最大重试，由负责人执行确认策略。'
    field_1: str = Field(
        alias='失败类型',
        min_length=1,
    )
    field_2: str = Field(
        alias='最大重试',
        min_length=1,
    )
    field_3: str = Field(
        alias='退避秒数',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='兜底动作',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class QuarantineInput(Intake):
    '规则管理员在隔离队列中核对任务编号和隔离原因，由负责人执行确认隔离。'
    field_1: str = Field(
        alias='任务编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='隔离原因',
        min_length=1,
    )
    field_3: str = Field(
        alias='隔离时间',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='释放条件',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class ReplayInput(Intake):
    '规则管理员在重放申请中核对原始任务和重放原因，由负责人执行核准重放。'
    field_1: str = Field(
        alias='原始任务',
        min_length=1,
    )
    field_2: str = Field(
        alias='重放原因',
        min_length=1,
    )
    field_3: str = Field(
        alias='目标规则集',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='核准人员',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class ProgressInput(Intake):
    '规则管理员在执行进度中核对任务编号和已处理行，由负责人执行登记进度。'
    field_1: str = Field(
        alias='任务编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='已处理行',
        min_length=1,
    )
    field_3: str = Field(
        alias='当前阶段',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='完成率',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class WindowInput(Intake):
    '规则管理员在调度窗口中核对窗口名称和开始时间，由负责人执行确认窗口。'
    field_1: str = Field(
        alias='窗口名称',
        min_length=1,
    )
    field_2: str = Field(
        alias='开始时间',
        min_length=1,
    )
    field_3: str = Field(
        alias='结束时间',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='并发上限',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class BatchInput(Intake):
    '规则管理员在批量提交中核对批次编号和数据集列表，由负责人执行确认批次。'
    field_1: str = Field(
        alias='批次编号',
        min_length=1,
    )
    field_2: str = Field(
        alias='数据集列表',
        min_length=1,
    )
    field_3: str = Field(
        alias='规则集编号',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='提交时间',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class RetentionInput(Intake):
    '规则管理员在留存策略中核对保留天数和清理范围，由负责人执行发布策略。'
    field_1: str = Field(
        alias='保留天数',
        min_length=1,
    )
    field_2: str = Field(
        alias='清理范围',
        min_length=1,
    )
    field_3: str = Field(
        alias='归档目标',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='执行方式',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class QualityInput(Intake):
    '规则管理员在质量统计中核对统计周期和总校验量，由负责人执行确认统计。'
    field_1: str = Field(
        alias='统计周期',
        min_length=1,
    )
    field_2: str = Field(
        alias='总校验量',
        min_length=1,
    )
    field_3: str = Field(
        alias='通过率',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='异常率',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class AuditInput(Intake):
    '规则管理员在操作审计中核对操作时间和操作类型，由负责人执行确认审计。'
    field_1: str = Field(
        alias='操作时间',
        min_length=1,
    )
    field_2: str = Field(
        alias='操作类型',
        min_length=1,
    )
    field_3: str = Field(
        alias='操作人员',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='影响任务',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class NoticeInput(Intake):
    '规则管理员在通知规则中核对触发条件和接收角色，由负责人执行确认通知。'
    field_1: str = Field(
        alias='触发条件',
        min_length=1,
    )
    field_2: str = Field(
        alias='接收角色',
        min_length=1,
    )
    field_3: str = Field(
        alias='通知渠道',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='模板编号',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class HandoverInput(Intake):
    '规则管理员在班次交接中核对交出人员和接班人员，由负责人执行完成交接。'
    field_1: str = Field(
        alias='交出人员',
        min_length=1,
    )
    field_2: str = Field(
        alias='接班人员',
        min_length=1,
    )
    field_3: str = Field(
        alias='未完成任务',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='接班时刻',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class FieldmapInput(Intake):
    '规则管理员在字段映射中核对源字段名和目标字段名，由负责人执行确认映射。'
    field_1: str = Field(
        alias='源字段名',
        min_length=1,
    )
    field_2: str = Field(
        alias='目标字段名',
        min_length=1,
    )
    field_3: str = Field(
        alias='转换规则',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='默认值',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


class ThresholdInput(Intake):
    '规则管理员在阈值模板中核对模板名称和适用规则，由负责人执行确认模板。'
    field_1: str = Field(
        alias='模板名称',
        min_length=1,
    )
    field_2: str = Field(
        alias='适用规则',
        min_length=1,
    )
    field_3: str = Field(
        alias='正常范围',
        min_length=1,
    )
    field_4: str | None = Field(
        alias='告警级别',
        default=None,
    )
    field_5: str | None = Field(
        alias='登记编号',
        default=None,
    )
    field_6: str | None = Field(
        alias='负责人',
        default=None,
    )
    field_7: str | None = Field(
        alias='生效版本',
        default=None,
    )
    field_8: str | None = Field(
        alias='附注',
        default=None,
    )


PAYLOADS = {
    'dataset': DatasetInput,
    'rule': RuleInput,
    'ruleset': RulesetInput,
    'task': TaskInput,
    'claim': ClaimInput,
    'report': ReportInput,
    'anomaly': AnomalyInput,
    'retry': RetryInput,
    'quarantine': QuarantineInput,
    'replay': ReplayInput,
    'progress': ProgressInput,
    'window': WindowInput,
    'batch': BatchInput,
    'retention': RetentionInput,
    'quality': QualityInput,
    'audit': AuditInput,
    'notice': NoticeInput,
    'handover': HandoverInput,
    'fieldmap': FieldmapInput,
    'threshold': ThresholdInput,
}
