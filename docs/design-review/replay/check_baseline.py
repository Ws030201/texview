"""Verify the archived observation data. This checks the old baseline, not a repaired UI."""
from pathlib import Path
import json,sys
root=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'evidence'
s=json.loads((root/'findings.json').read_text(encoding='utf-8'))
def check(label,result):
    print('相符' if result else '不符',label)
    if not result:errors.append(label)
errors=[]
check('记录完整',s.get('complete') is True)
check('截图齐全',len(s['regions'])==38 and all((root/(n+'.png')).is_file() for n in s['regions']))
check('A1 单稿筛选后的整包包含三份文稿',len(s['single']['visible'])==1 and len(s['zip']['files'])==9 and s['zip']['test'] is None and sum('/figures/' not in n and n.endswith('.pdf') for n in s['zip']['files'])==3)
check('A2 译稿搜索结果与实际打开的主稿不同',len(s['query']['visible'])==1 and '中文译稿' in s['query']['visible'][0] and s['opened'][0]=='experiment.pdf' and s['opened'][1]=='/ 3')
check('A3 顶部对照忽略所选，批量对照使用所选',s['pair_header']!=s['pair_selected'] and s['pair_batch']==s['pair_selected'])
check('A4 页面文案冲突','阅读最新稿' in s['stale'][0] and '待更新' in s['stale'][1])
check('B1 搜索清空仍可见的已选稿',s['selection_before']['selected']=='已选 1 篇' and not s['selection_still_visible']['selected'] and s['initial']['visible'][0] in s['selection_still_visible']['visible'])
check('B2 刷新关闭菜单',not s['menu_before'][0] and s['menu_after'][:2]==[True,'BODY'])
check('B3 后退未关闭预览',s['browser_back']['preview'] and s['browser_back']['tab']=='overview')
check('B4 横屏首卡不在首屏',any(d['viewport']==[844,390] and d['firstTop']>390 for d in s['project_sizes']))
check('B5 合成滚轮后两份首张纸宽度不同',len(set(s['pair_zoom']['firstSheets']))==2 and s['pair_zoom']['toolbar']=='width')
check('C1 八项目布局窗口测量',len(s['home_sizes'])==9 and s['list_visible']==3)
check('C2 同步切换文字与辅助状态',s['pair_on'][0]==s['pair_off'][0] and s['pair_on'][1]!=s['pair_off'][1])
check('C3 复制项目入口不会保留子目录',len(s['folder']['visible'])==1 and s['share_keys']==['project'] and len(s['shared_reopened']['visible'])==3)
check('C4 占位文字颜色与背景',s['light']['placeholder']=='rgb(118, 126, 115)' and s['light']['bg']=='rgb(247, 247, 241)')
check('正向验证 · 已选 ZIP',s['subset_zip']['test'] is None and len(s['subset_zip']['files'])==2 and any('译稿' in n for n in s['subset_zip']['files']) and any('extra' in n for n in s['subset_zip']['files']))
check('正向验证 · 续读保持',s['before_update'][1:]==['/ 4','2','body'] and s['after_update'][1:]==['/ 5','2','body'])
if errors:raise SystemExit('本次数据与存档不同。需要对照实际行为复核，差异可能来自改进、环境或异常。')
print('存档与验收报告的观察结果一致。这项核验不表示产品已修复。')
