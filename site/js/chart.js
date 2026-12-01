// Minimal SVG pressure–flow chart (no dependencies).
const NS = 'http://www.w3.org/2000/svg';

function el(name, attrs = {}, text) {
  const node = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
function niceStep(range, target = 6) {
  const raw = range / target;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  return (normalized < 1.5 ? 1 : normalized < 3 ? 2 : normalized < 7 ? 5 : 10) * magnitude;
}

export function drawPQChart(svg, {fanPts,sysPts,point,points=null}) {
  svg.replaceChildren(svg.querySelector('title') || el('title', {}, 'Pressure–flow chart'));
  const width=640,height=360,margin={left:56,right:16,top:16,bottom:44};
  const allFlow=[...fanPts,...sysPts].map((entry)=>entry[0]);
  const allPressure=[...fanPts,...sysPts].map((entry)=>entry[1]);
  const maxQ=Math.max(1,...allFlow)*1.02;
  const minP=Math.min(0,...allPressure),maxP=Math.max(0,...allPressure);
  const rawSpan=Math.max(1e-9,maxP-minP);
  const pressureStep=niceStep(rawSpan,5);
  const axisMinP=Math.floor(minP/pressureStep)*pressureStep;
  const axisMaxP=Math.ceil(maxP/pressureStep)*pressureStep;
  const pressureRange=Math.max(1e-9,axisMaxP-axisMinP);
  const x=(flow)=>margin.left+(flow/maxQ)*(width-margin.left-margin.right);
  const y=(pressure)=>height-margin.bottom-((pressure-axisMinP)/pressureRange)*(height-margin.top-margin.bottom);
  const grid=el('g',{class:'grid'}),axis=el('g',{class:'axis'});
  const flowStep=niceStep(maxQ);
  for(let flow=0;flow<=maxQ+1e-9;flow+=flowStep){
    grid.append(el('line',{x1:x(flow),x2:x(flow),y1:margin.top,y2:height-margin.bottom}));
    axis.append(el('text',{x:x(flow),y:height-margin.bottom+16,'text-anchor':'middle'},+flow.toFixed(4)));
  }
  for(let pressure=axisMinP;pressure<=axisMaxP+1e-9;pressure+=pressureStep){
    grid.append(el('line',{x1:margin.left,x2:width-margin.right,y1:y(pressure),y2:y(pressure)}));
    axis.append(el('text',{x:margin.left-8,y:y(pressure)+4,'text-anchor':'end'},+pressure.toFixed(4)));
  }
  axis.append(el('line',{x1:margin.left,x2:width-margin.right,y1:y(0),y2:y(0),class:'zero-pressure-line'}));
  axis.append(el('line',{x1:margin.left,x2:width-margin.right,y1:height-margin.bottom,y2:height-margin.bottom}));
  axis.append(el('line',{x1:margin.left,x2:margin.left,y1:margin.top,y2:height-margin.bottom}));
  axis.append(el('text',{x:(width+margin.left)/2,y:height-8,'text-anchor':'middle'},'Total flow (CFM)'));
  const labelY=(height-margin.bottom+margin.top)/2;
  axis.append(el('text',{x:14,y:labelY,'text-anchor':'middle',transform:'rotate(-90 14 '+labelY+')'},'Static pressure (mmH₂O)'));
  svg.append(grid,axis);
  const path=(samples)=>samples.map(([flow,pressure],index)=>(index?'L':'M')+x(flow).toFixed(1)+','+y(pressure).toFixed(1)).join('');
  const clip=el('clipPath',{id:'pq-clip'});
  clip.append(el('rect',{x:margin.left,y:margin.top,width:width-margin.left-margin.right,height:height-margin.top-margin.bottom}));
  svg.append(clip);
  svg.append(el('path',{d:path(sysPts),class:'system-line','clip-path':'url(#pq-clip)'}));
  svg.append(el('path',{d:path(fanPts),class:'fan-line','clip-path':'url(#pq-clip)'}));
  const markers=Array.isArray(points)?points:(point?[point]:[]);
  markers.forEach((marker,index)=>{
    svg.append(el('circle',{cx:x(marker[0]),cy:y(marker[1]),r:5,class:'op-point'}));
    const right=x(marker[0])>width*0.7;
    const offset=10+(index%2)*13;
    svg.append(el('text',{x:x(marker[0])+(right?-10:10),y:y(marker[1])-offset,
      'text-anchor':right?'end':'start',class:'op-label'},
      (index+1)+': '+marker[0].toFixed(1)+' CFM @ '+marker[1].toFixed(2)+' mmH₂O'));
  });
}
