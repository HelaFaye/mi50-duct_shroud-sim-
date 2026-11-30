mod serial;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(serial::SerialState::default())
        .invoke_handler(tauri::generate_handler![
            serial::list_serial_ports,
            serial::connect_serial,
            serial::disconnect_serial,
            serial::get_serial_status,
            serial::start_serial_log,
            serial::stop_serial_log
        ])
        .run(tauri::generate_context!())
        .expect("error while running MI50 Active Cooling desktop companion");
}
