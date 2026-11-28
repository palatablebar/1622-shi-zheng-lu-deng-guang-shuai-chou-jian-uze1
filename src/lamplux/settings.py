from .lamp_inventory.contracts import Field

EXPOSURE_UNIT = '待抽点照度下界差额 lx'
TITLE = '市政路灯光衰抽检'
ROLE = '照明养护巡检员'
OBJECT = '灯杆抽检单'
TARGET = '次轮照度勒克斯'
ALGORITHM = '保序回归（光衰单调曲线）'
MODE = 'regression'
IS_SURVIVAL = False
MODEL_EPOCH = 'lamplux-1.0'
REGIONS = ('快速路', '住区支路', '滨水步道')
SIGNAL_NAMES = ('wear_hours', 'supply_offset', 'spacing_shading', 'initial_intensity', 'wash_exposure')
RAW_EXPLAIN_INDEX = (0, 1, 4, 3, 5)
RESOURCE = '夜间抽检点位'
DEFAULT_BUDGET = 13
ACTION = '编入夜间抽检'
MANUAL_ACTION = '核对换灯记录'
NORMAL_ACTION = '常规周期'
WORKFLOW = '同一路段邻杆抽检受间距和封路窗口限制，先覆盖照度偏低和高等级路段。'
PLACEMENT_MODE = 'segment_gap'
POOL_LIMIT = 2
SEPARATE_CONTEXTS = True
HAS_WORKBENCH = True
SAMPLE_NAME = 'lamplux_register.csv'

FIELDS = (
    Field('hours', '累计点亮', '千小时', 2, 53, False),
    Field('voltage', '供电电压', 'V', 192, 247, False),
    Field('spacing', '相邻灯杆距离', 'm', 18, 69, False),
    Field('initial', '建档照度', 'lx', 11, 52, False),
    Field('canopy', '冠幅遮挡', '%', 0, 72, False),
    Field('clean_days', '清洗距今', '天', 2, 290, False),
)
