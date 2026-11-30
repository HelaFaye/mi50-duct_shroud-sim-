// Desktop-only USB serial adapter. In ordinary browsers this module is inert.
const $ = (id) => document.getElementById(id);

export async function initDesktopBridge() {
  const tauri = window.__TAURI__;
  if (!tauri?.core?.invoke || !tauri?.event?.listen) return false;

  const { invoke } = tauri.core;
  const { listen } = tauri.event;
  const output = $('serial-output');
  const status = $('serial-status');
  const chip = $('serial-status-chip');
  const portSelect = $('serial-port');
  const baudSelect = $('serial-baud');
  const refreshButton = $('serial-refresh');
  const connectButton = $('serial-connect');
  const disconnectButton = $('serial-disconnect');
  const logButton = $('serial-log');

  if (!output || !status || !chip || !portSelect || !baudSelect) return false;

  document.body.classList.add('desktop-app');
  let connected = false;
  let logging = false;
  let currentPort = '';

  function setStatus(message, isError = false) {
    status.textContent = message;
    status.classList.toggle('error', isError);
  }

  function setConnected(value, portName = currentPort) {
    connected = Boolean(value);
    currentPort = connected ? portName : '';
    chip.textContent = connected ? `Connected · ${currentPort}` : 'Not connected';
    connectButton.disabled = connected;
    disconnectButton.disabled = !connected;
    logButton.disabled = !connected;
    refreshButton.disabled = connected;
    portSelect.disabled = connected;
    baudSelect.disabled = connected;
    if (!connected && logging) setLogging(false);
  }

  function setLogging(value, path = '') {
    logging = Boolean(value);
    logButton.textContent = logging ? 'Stop capture' : 'Start capture';
    if (path) setStatus(`Capturing received bytes to ${path}`);
    else if (!logging && connected) setStatus('Connected. Raw serial data capture is active in the monitor.');
  }

  function appendOutput(line) {
    const previous = output.textContent === 'No serial data received.' ? '' : output.textContent;
    output.textContent = `${previous}${line}\n`.slice(-24000);
    output.scrollTop = output.scrollHeight;
  }

  async function refreshPorts() {
    refreshButton.disabled = true;
    setStatus('Scanning serial devices…');
    try {
      const ports = await invoke('list_serial_ports');
      const selected = portSelect.value;
      portSelect.replaceChildren();
      for (const port of ports) {
        const details = [];
        if (port.portType) details.push(port.portType);
        if (port.product) details.push(port.product);
        if (port.manufacturer) details.push(port.manufacturer);
        if (port.usbVid !== null && port.usbVid !== undefined) {
          details.push(`VID:PID ${port.usbVid.toString(16).padStart(4, '0').toUpperCase()}:${port.usbPid.toString(16).padStart(4, '0').toUpperCase()}`);
        }
        const option = new Option(
          details.length ? `${port.portName} — ${details.join(' · ')}` : port.portName,
          port.portName,
        );
        portSelect.add(option);
      }
      if (selected && ports.some((port) => port.portName === selected)) portSelect.value = selected;
      if (ports.length === 0) {
        portSelect.add(new Option('No serial devices found', ''));
        setStatus('No serial devices found. Connect a USB CDC device and scan again.');
      } else {
        setStatus(`Found ${ports.length} serial device(s).`);
      }
    } catch (error) {
      setStatus(`Device scan failed: ${String(error)}`, true);
    } finally {
      refreshButton.disabled = connected;
    }
  }

  await listen('serial-data', (event) => {
    const data = event.payload;
    const timestamp = new Date(Number(data.timestampUnixMs)).toISOString();
    appendOutput(`${timestamp} | RX ${data.portName} | ${data.byteCount} bytes\nHEX ${data.bytesHex}\nTXT ${data.asciiPreview}`);
  });

  await listen('serial-status', (event) => {
    const data = event.payload;
    if (data.connected) {
      setConnected(true, data.portName);
      setStatus(data.message);
    } else {
      setConnected(false);
      setStatus(data.message, /error|stopped|failed/i.test(data.message));
    }
  });

  await listen('serial-log-error', (event) => {
    setLogging(false);
    setStatus(String(event.payload), true);
  });

  refreshButton.addEventListener('click', refreshPorts);

  connectButton.addEventListener('click', async () => {
    if (!portSelect.value) {
      setStatus('Select a serial device first.', true);
      return;
    }
    connectButton.disabled = true;
    setStatus(`Opening ${portSelect.value}…`);
    try {
      const connection = await invoke('connect_serial', {
        portName: portSelect.value,
        baudRate: Number(baudSelect.value),
      });
      setConnected(connection.connected, connection.portName);
      setStatus(`Connected to ${connection.portName} at ${baudSelect.value} baud. Read-only; no bytes are transmitted.`);
      appendOutput(`--- Connected to ${connection.portName} at ${baudSelect.value} baud ---`);
    } catch (error) {
      setConnected(false);
      setStatus(String(error), true);
    }
  });

  disconnectButton.addEventListener('click', async () => {
    disconnectButton.disabled = true;
    try {
      if (logging) {
        await invoke('stop_serial_log');
        setLogging(false);
      }
      await invoke('disconnect_serial');
      setConnected(false);
      setStatus('Disconnected.');
      appendOutput('--- Disconnected ---');
    } catch (error) {
      setStatus(String(error), true);
      disconnectButton.disabled = false;
    }
  });

  logButton.addEventListener('click', async () => {
    logButton.disabled = true;
    try {
      if (logging) {
        await invoke('stop_serial_log');
        setLogging(false);
        setStatus('Capture saved and closed.');
      } else {
        const path = await invoke('start_serial_log');
        setLogging(true, path);
      }
    } catch (error) {
      setStatus(String(error), true);
    } finally {
      logButton.disabled = !connected;
    }
  });

  const existing = await invoke('get_serial_status').catch(() => null);
  if (existing?.connected) {
    setConnected(true, existing.portName);
    setStatus(`Already connected to ${existing.portName}. Reconnect is not required.`);
  } else {
    await refreshPorts();
  }

  return true;
}
