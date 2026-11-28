export function draw(target, data, {node, mark, choose}) {
  const road = node('div');
  const strips = Object.keys(data.cohorts.current_by_region);
  for (const route of strips) {
    const points = data.decisions.filter(row=>row.region===route && row.estimate!==null)
      .sort((left,right)=>left.pool.localeCompare(right.pool) || left.key.localeCompare(right.key)).slice(0,6);
    if (!points.length) continue;
    const lane = node('section','','road-slice'); lane.append(node('h3',route));
    for (const row of points) {
      const light = node('button','','viz-button');
      light.type='button'; light.dataset.key=row.key;
      const roadLimit = route.includes('快速') ? 17 : 11;
      const below = row.estimate < roadLimit;
      light.setAttribute('aria-label',`${row.key} 预测 ${mark(row.estimate)} lx，${below ? '低于' : '达到'}维护值`);
      light.style.setProperty('--lux-bg',below?'#f3d8b6':`hsl(151 28% ${92-Math.min(15,row.estimate*.35)}%)`);
      light.append(node('strong',`${mark(row.estimate)} lx`),node('small',row.pool));
      light.onclick=()=>choose(row.key);
      lane.append(light);
    }
    for (let index=points.length;index<6;index+=1) lane.append(node('i'));
    road.append(lane);
  }
  target.replaceChildren(road,node('p','以巡测序列显示代表点位。黄褐色标记低于路段维护照度的点。','chart-caption'));
}
