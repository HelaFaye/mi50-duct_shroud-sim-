use serde::Serialize;
use serialport::{DataBits, FlowControl, Parity, SerialPortType, StopBits};
use std::{
    fs::{self, OpenOptions},
    io::{BufWriter, Read, Write},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread::{self, JoinHandle},
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use tauri::{AppHandle, Emitter, Manager, State};

const READ_TIMEOUT: Duration = Duration::from_millis(100);
const READ_BUFFER_BYTES: usize = 2048;
const MIN_BAUD_RATE: u32 = 1_200;
const MAX_BAUD_RATE: u32 = 3_000_000;

#[derive(Default)]
pub struct SerialState {
    session: Mutex<Option<SerialSession>>,
    log_writer: Arc<Mutex<Option<BufWriter<std::fs::File>>>>,
}

struct SerialSession {
    port_name: String,
    baud_rate: u32,
    stop: Arc<AtomicBool>,
    connected: Arc<AtomicBool>,
    worker: JoinHandle<()>,
}

impl Drop for SerialState {
    fn drop(&mut self) {
        if let Ok(slot) = self.session.get_mut() {
            if let Some(session) = slot.take() {
                session.stop.store(true, Ordering::Release);
                let _ = session.worker.join();
            }
        }
        if let Ok(mut slot) = self.log_writer.lock() {
            if let Some(mut writer) = slot.take() {
                let _ = writer.flush();
            }
        }
    }
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SerialPortInfo {
    port_name: String,
    port_type: String,
    usb_vid: Option<u16>,
    usb_pid: Option<u16>,
    manufacturer: Option<String>,
    product: Option<String>,
    serial_number: Option<String>,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct SerialDataEvent {
    port_name: String,
    timestamp_unix_ms: u128,
    byte_count: usize,
    bytes_hex: String,
    ascii_preview: String,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
struct SerialStatusEvent {
    port_name: String,
    connected: bool,
    message: String,
}

#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SerialConnectionStatus {
    port_name: String,
    connected: bool,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct CaptureHeader {
    record_type: &'static str,
    schema: &'static str,
    started_at_unix_ms: u128,
    port_name: String,
    baud_rate: u32,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct CaptureChunk {
    record_type: &'static str,
    timestamp_unix_ms: u128,
    port_name: String,
    direction: &'static str,
    byte_count: usize,
    bytes_hex: String,
}

fn unix_time_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}

fn bytes_to_hex(bytes: &[u8]) -> String {
    bytes
        .iter()
        .map(|byte| format!("{byte:02X}"))
        .collect::<Vec<_>>()
        .join(" ")
}

fn ascii_preview(bytes: &[u8]) -> String {
    bytes
        .iter()
        .map(|byte| match *byte {
            b' '..=b'~' => char::from(*byte),
            b'\r' => '␍',
            b'\n' => '␊',
            b'\t' => '⇥',
            _ => '·',
        })
        .collect()
}

fn emit_status(app: &AppHandle, port_name: &str, connected: bool, message: &str) {
    let _ = app.emit(
        "serial-status",
        SerialStatusEvent {
            port_name: port_name.to_owned(),
            connected,
            message: message.to_owned(),
        },
    );
}

#[tauri::command]
pub fn list_serial_ports() -> Result<Vec<SerialPortInfo>, String> {
    let ports = serialport::available_ports().map_err(|error| error.to_string())?;

    Ok(ports
        .into_iter()
        .map(|port| match port.port_type {
            SerialPortType::UsbPort(usb) => SerialPortInfo {
                port_name: port.port_name,
                port_type: "USB".to_owned(),
                usb_vid: Some(usb.vid),
                usb_pid: Some(usb.pid),
                manufacturer: usb.manufacturer,
                product: usb.product,
                serial_number: usb.serial_number,
            },
            SerialPortType::BluetoothPort => SerialPortInfo {
                port_name: port.port_name,
                port_type: "Bluetooth".to_owned(),
                usb_vid: None,
                usb_pid: None,
                manufacturer: None,
                product: None,
                serial_number: None,
            },
            SerialPortType::PciPort => SerialPortInfo {
                port_name: port.port_name,
                port_type: "PCI".to_owned(),
                usb_vid: None,
                usb_pid: None,
                manufacturer: None,
                product: None,
                serial_number: None,
            },
            SerialPortType::Unknown => SerialPortInfo {
                port_name: port.port_name,
                port_type: "Unknown".to_owned(),
                usb_vid: None,
                usb_pid: None,
                manufacturer: None,
                product: None,
                serial_number: None,
            },
        })
        .collect())
}

#[tauri::command]
pub fn connect_serial(
    app: AppHandle,
    state: State<'_, SerialState>,
    port_name: String,
    baud_rate: u32,
) -> Result<SerialConnectionStatus, String> {
    let port_name = port_name.trim().to_owned();
    if port_name.is_empty() {
        return Err("Select a serial port first.".to_owned());
    }
    if !(MIN_BAUD_RATE..=MAX_BAUD_RATE).contains(&baud_rate) {
        return Err(format!(
            "Baud rate must be between {MIN_BAUD_RATE} and {MAX_BAUD_RATE}."
        ));
    }

    let mut slot = state
        .session
        .lock()
        .map_err(|_| "Serial session state is unavailable.".to_owned())?;
    if let Some(existing) = slot.as_ref() {
        if existing.connected.load(Ordering::Acquire) {
            return Err(format!("Already connected to {}.", existing.port_name));
        }
    }
    if let Some(stale) = slot.take() {
        stale.stop.store(true, Ordering::Release);
        let _ = stale.worker.join();
    }

    let mut port = serialport::new(&port_name, baud_rate)
        .data_bits(DataBits::Eight)
        .flow_control(FlowControl::None)
        .parity(Parity::None)
        .stop_bits(StopBits::One)
        .timeout(READ_TIMEOUT)
        .dtr_on_open(false)
        .preserve_dtr_on_open()
        .open()
        .map_err(|error| format!("Could not open {port_name}: {error}"))?;

    let stop = Arc::new(AtomicBool::new(false));
    let connected = Arc::new(AtomicBool::new(true));
    let thread_stop = Arc::clone(&stop);
    let thread_connected = Arc::clone(&connected);
    let thread_port_name = port_name.clone();
    let thread_app = app.clone();
    let log_writer = Arc::clone(&state.log_writer);

    let worker = thread::Builder::new()
        .name("mi50-serial-reader".to_owned())
        .spawn(move || {
            let mut buffer = [0_u8; READ_BUFFER_BYTES];

            while !thread_stop.load(Ordering::Acquire) {
                match port.read(&mut buffer) {
                    Ok(0) => continue,
                    Ok(count) => {
                        let chunk = &buffer[..count];
                        let timestamp = unix_time_ms();
                        let hex = bytes_to_hex(chunk);

                        if let Ok(mut log_slot) = log_writer.lock() {
                            let write_failed = if let Some(writer) = log_slot.as_mut() {
                                let record = CaptureChunk {
                                    record_type: "rx",
                                    timestamp_unix_ms: timestamp,
                                    port_name: thread_port_name.clone(),
                                    direction: "device_to_host",
                                    byte_count: count,
                                    bytes_hex: hex.clone(),
                                };
                                serde_json::to_writer(&mut *writer, &record).is_err()
                                    || writer.write_all(b"\n").is_err()
                                    || writer.flush().is_err()
                            } else {
                                false
                            };

                            if write_failed {
                                *log_slot = None;
                                let _ = thread_app.emit(
                                    "serial-log-error",
                                    "Serial log write failed; capture has been stopped.",
                                );
                            }
                        }

                        let _ = thread_app.emit(
                            "serial-data",
                            SerialDataEvent {
                                port_name: thread_port_name.clone(),
                                timestamp_unix_ms: timestamp,
                                byte_count: count,
                                bytes_hex: hex,
                                ascii_preview: ascii_preview(chunk),
                            },
                        );
                    }
                    Err(error)
                        if matches!(
                            error.kind(),
                            serialport::ErrorKind::Io(std::io::ErrorKind::TimedOut)
                                | serialport::ErrorKind::Io(std::io::ErrorKind::WouldBlock)
                                | serialport::ErrorKind::Io(std::io::ErrorKind::Interrupted)
                        ) =>
                    {
                        continue;
                    }
                    Err(error) => {
                        emit_status(
                            &thread_app,
                            &thread_port_name,
                            false,
                            &format!("Serial read stopped: {error}"),
                        );
                        break;
                    }
                }
            }

            thread_connected.store(false, Ordering::Release);
            emit_status(
                &thread_app,
                &thread_port_name,
                false,
                "Serial connection closed.",
            );
        })
        .map_err(|error| format!("Could not start serial reader: {error}"))?;

    *slot = Some(SerialSession {
        port_name: port_name.clone(),
        baud_rate,
        stop,
        connected,
        worker,
    });

    emit_status(
        &app,
        &port_name,
        true,
        &format!("Connected at {baud_rate} baud (read-only capture)."),
    );

    Ok(SerialConnectionStatus {
        port_name,
        connected: true,
    })
}

#[tauri::command]
pub fn disconnect_serial(
    app: AppHandle,
    state: State<'_, SerialState>,
) -> Result<(), String> {
    let session = state
        .session
        .lock()
        .map_err(|_| "Serial session state is unavailable.".to_owned())?
        .take();

    if let Some(session) = session {
        session.stop.store(true, Ordering::Release);
        let port_name = session.port_name.clone();
        session
            .worker
            .join()
            .map_err(|_| "Serial reader thread failed while stopping.".to_owned())?;
        emit_status(&app, &port_name, false, "Disconnected by user.");
    }

    Ok(())
}

#[tauri::command]
pub fn get_serial_status(
    state: State<'_, SerialState>,
) -> Result<Option<SerialConnectionStatus>, String> {
    let slot = state
        .session
        .lock()
        .map_err(|_| "Serial session state is unavailable.".to_owned())?;

    Ok(slot.as_ref().map(|session| SerialConnectionStatus {
        port_name: session.port_name.clone(),
        connected: session.connected.load(Ordering::Acquire),
    }))
}

#[tauri::command]
pub fn start_serial_log(
    app: AppHandle,
    state: State<'_, SerialState>,
) -> Result<String, String> {
    let session = state
        .session
        .lock()
        .map_err(|_| "Serial session state is unavailable.".to_owned())?;
    let session = session
        .as_ref()
        .filter(|session| session.connected.load(Ordering::Acquire))
        .ok_or_else(|| "Connect a serial device before starting a capture.".to_owned())?;

    let mut log_slot = state
        .log_writer
        .lock()
        .map_err(|_| "Serial log state is unavailable.".to_owned())?;
    if log_slot.is_some() {
        return Err("A serial capture is already running.".to_owned());
    }

    let data_dir = app
        .path()
        .app_data_dir()
        .map_err(|error| format!("Could not resolve application data directory: {error}"))?;
    let capture_dir = data_dir.join("captures");
    fs::create_dir_all(&capture_dir)
        .map_err(|error| format!("Could not create capture directory: {error}"))?;

    let started_at = unix_time_ms();
    let capture_path = capture_dir.join(format!("serial-capture-{started_at}.jsonl"));
    let file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&capture_path)
        .map_err(|error| format!("Could not create serial capture: {error}"))?;
    let mut writer = BufWriter::new(file);

    let header = CaptureHeader {
        record_type: "session",
        schema: "mi50-serial-capture-v1",
        started_at_unix_ms: started_at,
        port_name: session.port_name.clone(),
        baud_rate: session.baud_rate,
    };
    serde_json::to_writer(&mut writer, &header)
        .map_err(|error| format!("Could not write capture header: {error}"))?;
    writer
        .write_all(b"\n")
        .and_then(|_| writer.flush())
        .map_err(|error| format!("Could not flush capture header: {error}"))?;

    *log_slot = Some(writer);
    Ok(capture_path.display().to_string())
}

#[tauri::command]
pub fn stop_serial_log(state: State<'_, SerialState>) -> Result<(), String> {
    let writer = state
        .log_writer
        .lock()
        .map_err(|_| "Serial log state is unavailable.".to_owned())?
        .take();

    if let Some(mut writer) = writer {
        writer
            .flush()
            .map_err(|error| format!("Could not flush serial capture: {error}"))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_encoding_is_stable_and_uppercase() {
        assert_eq!(bytes_to_hex(&[0x00, 0x0a, 0x7f, 0xff]), "00 0A 7F FF");
    }

    #[test]
    fn ascii_preview_preserves_printable_bytes_and_marks_controls() {
        assert_eq!(ascii_preview(b"OK\r\n\t\x00"), "OK␍␊⇥·");
    }
}
