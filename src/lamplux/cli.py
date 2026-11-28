from argparse import ArgumentParser
from json import dumps, loads
from pathlib import Path
import sys

from .settings import DEFAULT_BUDGET, SAMPLE_NAME, TITLE
from .maintenance_cutoffs.contracts import Windows
from .lamp_inventory.service import inspect_path, isolation_counts
from .survey_segments.contracts import Scenario
from .shift_revision.contracts import ShiftContext
from .shift_revision.service import revise_shift
from .lighting_ledger.service import history, latest, manifest, publish
from .process import load_path, preview
from .comparison import inspect_tradeoff


def parser() -> ArgumentParser:
    cli = ArgumentParser(description=TITLE)
    cli.add_argument('--source',type=Path,default=Path(f'sample_data/{SAMPLE_NAME}'))
    cli.add_argument('--store',type=Path,default=Path('state'))
    commands = cli.add_subparsers(dest='command',required=True)
    commands.add_parser('validate',help='清点可导入和隔离数据')
    for name, help_text in [('preview','生成待办与半开排班窗'),('replay','输出拟合、校准和近窗回放'),
                            ('manifest','输出当前处置 CSV'),('publish','按预览摘要发布')]:
        params = commands.add_parser(name,help=help_text)
        params.add_argument('--budget',type=int,default=DEFAULT_BUDGET)
        params.add_argument('--reserve',type=int,default=0)
        params.add_argument('--region')
        params.add_argument('--start',type=int,default=360)
        params.add_argument('--stop',type=int,default=1005)
        params.add_argument('--asof',type=int,default=126)
        if name=='manifest':
            params.add_argument('--output',type=Path)
        if name=='publish':
            params.add_argument('--expected-revision',type=int,required=True)
            params.add_argument('--id',required=True)
    comparison = commands.add_parser('compare',help='复算两套预算并列明受影响的处置')
    comparison.add_argument('--from-budget',type=int,default=DEFAULT_BUDGET)
    comparison.add_argument('--to-budget',type=int,required=True)
    comparison.add_argument('--reserve',type=int,default=0)
    comparison.add_argument('--region')
    revision = commands.add_parser('revision',help='对当班清单应用迟到复测并增量重裁')
    revision.add_argument('--retests',type=Path,required=True,help='复测记录 JSON 文件')
    revision.add_argument('--mobile',type=int,default=1)
    revision.add_argument('--started',default='',help='逗号分隔的已开工杆位')
    revision.add_argument('--start',type=int,default=360)
    revision.add_argument('--stop',type=int,default=1005)
    revision.add_argument('--gap-buffer',type=int,default=10)
    ledger = commands.add_parser('ledger',help='读取已发布版本')
    ledger.add_argument('--latest',action='store_true')
    return cli


def as_json(value) -> str:
    return dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)


def run(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command=='validate':
            source = inspect_path(args.source)
            print(as_json({**source.counts(),'reasons':isolation_counts(source),'sha256':source.dataset_hash}))
            return 0
        if args.command=='ledger':
            print(as_json(latest(args.store) if args.latest else history(args.store)))
            return 0
        if args.command=='compare':
            original = Scenario(args.from_budget,args.reserve,args.region)
            proposed = Scenario(args.to_budget,args.reserve,args.region)
            print(as_json(inspect_tradeoff(load_path(args.source),original,proposed)))
            return 0
        if args.command=='revision':
            payload = loads(args.retests.read_text(encoding='utf-8'))
            rows = payload['retests'] if isinstance(payload,dict) else payload
            baseline = preview(load_path(args.source),Scenario(DEFAULT_BUDGET),Windows())
            context = ShiftContext(args.start,args.stop,args.mobile,args.gap_buffer)
            started = frozenset(token.strip() for token in args.started.split(',') if token.strip())
            report = revise_shift(baseline.payload['decisions'],rows,context,started)
            print(as_json({'id':baseline.identifier,'result':report.as_dict()}))
            return 0
        scenario = Scenario(args.budget,args.reserve,args.region,args.start,args.stop)
        result = preview(load_path(args.source),scenario,Windows(asof=args.asof))
        if args.command=='publish':
            if args.id!=result.identifier:
                raise ValueError('预览摘要与待发布参数不一致')
            print(as_json(publish(args.store,result,args.expected_revision)))
        elif args.command=='manifest':
            text = manifest(result.payload)
            if args.output is None:
                print(text,end='')
            else:
                args.output.write_text('\ufeff'+text,encoding='utf-8')
        elif args.command=='replay':
            body = result.payload
            print(as_json({key:body[key] for key in ('cohorts','model','replay','holdout_points','drift')}))
        else:
            print(as_json({'id':result.identifier,'plan':result.payload}))
    except (ValueError,OSError) as error:
        print(str(error),file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':
    raise SystemExit(run())
