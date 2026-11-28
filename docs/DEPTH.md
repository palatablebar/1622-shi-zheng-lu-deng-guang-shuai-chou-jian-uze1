# 业务模块与回归证据

AI/ML / 传统ML · 中型

## 功能模块

| 编号 | 业务模块 | 交付内容 | 核心文件 | 测试文件 |
| --- | --- | --- | --- | --- |
| M1 | `lamp_inventory` | 验签、换版与隔离 | `src/lamplux/lamp_inventory/contracts.py` `src/lamplux/lamp_inventory/parsing.py` `src/lamplux/lamp_inventory/service.py` | `tests/test_lamp_inventory.py` |
| M2 | `maintenance_cutoffs` | 按可见时点冻结样本和结果 | `src/lamplux/maintenance_cutoffs/contracts.py` `src/lamplux/maintenance_cutoffs/revisions.py` `src/lamplux/maintenance_cutoffs/service.py` | `tests/test_maintenance_cutoffs.py` |
| M3 | `photometry_context` | 形成训练与当班共用的领域特征 | `src/lamplux/photometry_context/contracts.py` `src/lamplux/photometry_context/indicators.py` `src/lamplux/photometry_context/service.py` | `tests/test_photometry_context.py` |
| M4 | `lux_depreciation` | 估计业务结果并输出本地归因 | `src/lamplux/lux_depreciation/contracts.py` `src/lamplux/lux_depreciation/estimator.py` `src/lamplux/lux_depreciation/service.py` | `tests/test_lux_depreciation.py` |
| M5 | `night_replay` | 逐窗校准并与历史基线比较 | `src/lamplux/night_replay/contracts.py` `src/lamplux/night_replay/calibration.py` `src/lamplux/night_replay/service.py` | `tests/test_night_replay.py` |
| M6 | `pole_population` | 识别缺测、未建档与分布变动 | `src/lamplux/pole_population/contracts.py` `src/lamplux/pole_population/distribution.py` `src/lamplux/pole_population/service.py` | `tests/test_pole_population.py` |
| M7 | `survey_segments` | 按业务规则锁定和分派资源 | `src/lamplux/survey_segments/contracts.py` `src/lamplux/survey_segments/domain.py` `src/lamplux/survey_segments/service.py` | `tests/test_survey_segments.py` |
| M8 | `lighting_ledger` | 按版本发布、导出、回查与对账 | `src/lamplux/lighting_ledger/contracts.py` `src/lamplux/lighting_ledger/storage.py` `src/lamplux/lighting_ledger/service.py` | `tests/test_lighting_ledger.py` |
| M9 | `shift_revision` | 迟到复测对当班清单的增量重裁 | `src/lamplux/shift_revision/contracts.py` `src/lamplux/shift_revision/engine.py` `src/lamplux/shift_revision/service.py` | `tests/test_shift_revision.py` |

## 高风险边界

| 编号 | 可观察后果 | 处理位置 | 回归用例 |
| --- | --- | --- | --- |
| TRAP-14 | 同版互斥读数隔离后继续处理其他单据 | `src/lamplux/maintenance_cutoffs/service.py` | `tests/test_maintenance_cutoffs.py::test_exact_resends_and_conflicts` |
| TRAP-19 | 单据锁定优先于排队和默认动作 | `src/lamplux/survey_segments/service.py` | `tests/test_survey_segments.py::test_locked_cannot_book` |
| TRAP-23 | 可见日等于截止的单据属于下一个窗口 | `src/lamplux/maintenance_cutoffs/service.py` | `tests/test_maintenance_cutoffs.py::test_at_cut_is_future` |
| TRAP-26 | 陈旧发布请求保留已生效的派工版 | `src/lamplux/lighting_ledger/service.py` | `tests/test_lighting_ledger.py::test_stale_leaves_head` |
| TRAP-32 | 恒定训练轴避免除零和新偏移误放 | `src/lamplux/photometry_context/service.py` | `tests/test_photometry_context.py::test_constant_axis` |
| TRAP-42 | 未来修订绝不替换前序训练证据 | `src/lamplux/maintenance_cutoffs/service.py` | `tests/test_maintenance_cutoffs.py::test_late_revision_cannot_revise_past` |
| TRAP-43 | 回放没有正例时说明指标不可定义 | `src/lamplux/night_replay/service.py` | `tests/test_night_replay.py::test_no_positive_average_precision` |
| TRAP-44 | 未建档片区会拒识，异常流量高时禁止发布 | `src/lamplux/pole_population/service.py` | `tests/test_pole_population.py::test_unseen_blocks_when_majority` |
| TRAP-53 | 批中相邻样本不改变单条评分 | `src/lamplux/lux_depreciation/service.py` | `tests/test_lux_depreciation.py::test_point_invariance` |
| TRAP-54 | 账簿参数变化会改变模型摘要并重算 | `src/lamplux/lux_depreciation/service.py` | `tests/test_lux_depreciation.py::test_fitted_signature_tracks_source` |
| TRAP-61 | 已发窗口不得因复测被无故挪动，已开工只回查 | `src/lamplux/shift_revision/engine.py` | `tests/test_shift_revision.py::test_booked_unstarted_window_is_not_moved` |
| TRAP-62 | 机动点优先于替换低保护点位，替换须同杆位且可顺延 | `src/lamplux/shift_revision/engine.py` | `tests/test_shift_revision.py::test_replaces_lowest_protection_when_mobile_exhausted` |
| TRAP-63 | 相同复测重算幂等，与到达顺序无关 | `src/lamplux/shift_revision/engine.py` | `tests/test_shift_revision.py::test_same_retests_recalculate_identically` |
