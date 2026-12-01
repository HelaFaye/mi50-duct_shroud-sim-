// Small dependency-free SVG response charts for the M9 resistance trade-off view.
const NS = 'http://www.w3.org/2000/svg';

function node(name, attrs = {}, content) {
  const element = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, String(value));
  if (content !== undefined) element.textContent = content;
  return element;
}

function niceStep(range, target = 5) {
  if (!(range > 0)) return 1;
  const raw = range / target;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / magnitude;
  return (fraction < 1.5 ? 1 : fraction < 3 ? 2 : fraction < 7 ? 5 : 10) * magnitude;
}

const fmt = (value, digits = 2) => Number.isFinite(value) ? Number(value.toFixed(digits)).toString() : '—';

export function drawMeasuredFanResponseChart(svg, response, metric) {
  if (!svg || typeof svg.replaceChildren !== 'function') throw new TypeError('an SVG element is required');
  if (!response || !Array.isArray(response.points)) throw new TypeError('a selected response series is required');
  if (metric !== 'flow' && metric !== 'power') throw new RangeError('metric must be flow or power');

  const valueKey = metric === 'flow' ? 'total_flow_cfm' : 'array_power_w_estimate';
  const axisLabel = metric === 'flow' ? 'Total airflow (CFM)' : 'Estimated array power (W)';
  const title = metric === 'flow' ? 'Total airflow versus system-resistance multiplier' : 'Estimated array electrical power versus system-resistance multiplier';
  const width = 720, height = 320, margin = { left: 70, right: 24, top: 22, bottom: 58 };
  const data = response.points;
  const valid = data.filter((point) => point.status === 'unique_intersection'
    && Number.isFinite(point[valueKey]) && point.resistance_multiplier > 0);
  const titleNode = node('title', {}, title);
  const descNode = node('desc', {}, 'Logarithmic resistance-multiplier axis. Markers are shown only for scenarios with exactly one isolated mathematical intersection. Unavailable scenarios remain gaps and are listed in the table.');
  svg.replaceChildren(titleNode, descNode);
  svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);

  if (valid.length === 0) {
    svg.append(node('text', { x: width / 2, y: height / 2, 'text-anchor': 'middle', class: 'response-empty' },
      'No uniquely solved scenarios are available for this selection.'));
    return;
  }

  const multipliers = data.map((point) => point.resistance_multiplier);
  let minLog = Math.log10(Math.min(...multipliers));
  let maxLog = Math.log10(Math.max(...multipliers));
  if (maxLog - minLog < 1e-12) { minLog -= 0.5; maxLog += 0.5; }
  const values = valid.map((point) => point[valueKey]);
  const yMax = Math.max(1e-9, ...values) * 1.12;
  const step = niceStep(yMax, 5);
  const yTop = Math.ceil(yMax / step) * step;
  const x = (multiplier) => margin.left
    + ((Math.log10(multiplier) - minLog) / (maxLog - minLog)) * (width - margin.left - margin.right);
  const y = (value) => height - margin.bottom
    - (value / yTop) * (height - margin.top - margin.bottom);

  const grid = node('g', { class: 'response-grid' });
  const axes = node('g', { class: 'response-axis' });
  const xTicks = data.length <= 8 ? multipliers : multipliers.filter((value, index) =>
    index === 0 || index === multipliers.length - 1 || index % Math.ceil(multipliers.length / 6) === 0);
  for (const multiplier of xTicks) {
    const px = x(multiplier);
    grid.append(node('line', { x1: px, x2: px, y1: margin.top, y2: height - margin.bottom }));
    axes.append(node('text', { x: px, y: height - margin.bottom + 18, 'text-anchor': 'middle' }, fmt(multiplier, 3) + '×'));
  }
  for (let value = 0; value <= yTop + step * 1e-9; value += step) {
    const py = y(value);
    grid.append(node('line', { x1: margin.left, x2: width - margin.right, y1: py, y2: py }));
    axes.append(node('text', { x: margin.left - 9, y: py + 4, 'text-anchor': 'end' }, fmt(value, 2)));
  }
  axes.append(node('line', { x1: margin.left, x2: width - margin.right, y1: height - margin.bottom, y2: height - margin.bottom }));
  axes.append(node('line', { x1: margin.left, x2: margin.left, y1: margin.top, y2: height - margin.bottom }));
  axes.append(node('text', { x: (width + margin.left - margin.right) / 2, y: height - 9, 'text-anchor': 'middle' },
    'System-resistance multiplier (log scale)'));
  axes.append(node('text', { x: 16, y: height / 2, 'text-anchor': 'middle', transform: 'rotate(-90 16 ' + (height / 2) + ')' }, axisLabel));
  svg.append(grid, axes);

  const lineGroup = node('g', { class: 'response-series ' + metric });
  let segment = [];
  const flushSegment = () => {
    if (segment.length >= 2) {
      const d = segment.map((point, index) => (index ? 'L' : 'M')
        + x(point.resistance_multiplier).toFixed(2) + ',' + y(point[valueKey]).toFixed(2)).join('');
      lineGroup.append(node('path', { d }));
    }
    segment = [];
  };
  for (const point of data) {
    if (point.status === 'unique_intersection' && Number.isFinite(point[valueKey])) segment.push(point);
    else flushSegment();
  }
  flushSegment();
  svg.append(lineGroup);

  for (const point of valid) {
    const marker = node('circle', {
      cx: x(point.resistance_multiplier), cy: y(point[valueKey]), r: 5,
      class: 'response-marker',
    });
    const tooltip = metric === 'flow'
      ? point.total_flow_cfm.toFixed(3) + ' CFM'
      : point.array_power_w_estimate.toFixed(3) + ' W estimated array power';
    marker.append(node('title', {}, point.resistance_multiplier + '× resistance: ' + tooltip
      + '; ' + point.interpolated_fan_speed_rpm.toFixed(0) + ' RPM; ' + point.status));
    svg.append(marker);
  }
}
