from flask import Flask, request, jsonify, render_template_string
import pandas as pd
from datetime import datetime
import os
import uuid

app = Flask(__name__)
DB_FILE = 'database.csv'
command_map = {}
LOG_FILE = "server_log.txt"

# Log function for server
def log_message(message):
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - {message}\n")

# Tạo file CSV nếu chưa tồn tại
if not os.path.exists(DB_FILE) or os.path.getsize(DB_FILE) == 0:
    df = pd.DataFrame(columns=[
        'UID', 'LicensePlate', 'VehicleType',
        'TimeIn', 'TimeOut', 'Status', 'RetryCount'
    ])
    df.to_csv(DB_FILE, index=False)

def correct_plate(plate):
    subs = {
        'O': '0', 'I': '1', 'L': '1', 'Z': '2', 'S': '5', 'B': '8', 'J': '3', '4': 'A'
    }
    return ''.join(subs.get(c, c) for c in plate.upper())

# ========== CỔNG VÀO ==========

@app.route('/entry', methods=['POST'])
def entry():
    data = request.get_json()
    uid = data.get('uid')
    time_in = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    df = pd.read_csv(DB_FILE)
    df.loc[len(df)] = [uid, "", "", time_in, "", "Đang gửi", 0]
    df.to_csv(DB_FILE, index=False)
    log_message(f"UID {uid} vào, trạng thái: Đang gửi")
    return jsonify({"status": "ok"})

@app.route('/get_pending_uid')
def get_pending_uid():
    df = pd.read_csv(DB_FILE, dtype={"LicensePlate": str})
    pending = df[
        (df['Status'] == "Đang gửi") &
        ((df['LicensePlate'].isnull()) | (df['LicensePlate'] == "") | (df['LicensePlate'] == "UNKNOWN"))
    ]
    if pending.empty:
        log_message("Không có UID chờ xử lý tại cổng vào")
        return jsonify({"uid": None})
    uid = str(pending.iloc[0]['UID'])
    log_message(f"UID chờ xử lý (cổng vào): {uid}")
    return jsonify({"uid": uid})

@app.route('/result', methods=['POST'])
def result():
    data = request.get_json()
    uid = data.get('uid')
    plate = data.get('plate', '').strip()
    vehicle_type = data.get('vehicle_type', '').strip()

    df = pd.read_csv(DB_FILE)
    idx = df[(df['UID'] == uid) & (df['Status'] == 'Đang gửi')].index

    if not idx.empty:
        if plate == "" or plate.upper() == "UNKNOWN":
            df.loc[idx[-1], ['LicensePlate', 'VehicleType', 'Status']] = [plate, vehicle_type, 'Lỗi biển số']
            df.to_csv(DB_FILE, index=False)
            log_message(f"UID {uid}: Lỗi biển số không hợp lệ")
            return jsonify({"status": "error", "message": "Biển số không hợp lệ"})
        else:
            df.loc[idx[-1], ['LicensePlate', 'VehicleType', 'Status']] = [plate, vehicle_type, 'Đã vào']
            df.to_csv(DB_FILE, index=False)
            command_map[uid] = "open"
            log_message(f"UID {uid}: Đã vào, biển số: {plate}, loại xe: {vehicle_type}")
            return jsonify({"status": "ok"})

    log_message(f"UID {uid}: Không tồn tại hoặc không ở trạng thái Đang gửi")
    return jsonify({"status": "error", "message": "UID không tồn tại"})

# ========== CỔNG RA ==========

@app.route('/request_exit', methods=['POST'])
def request_exit():
    data = request.get_json()
    uid = data.get('uid')
    log_message(f"ESP gửi yêu cầu ra cho UID: {uid}")

    df = pd.read_csv(DB_FILE)
    idx = df[
        (df['UID'] == uid) & (df['Status'] == 'Đã vào') & (df['RetryCount'].fillna(0) < 3)
    ].index

    if not idx.empty:
        df.loc[idx[-1], ['TimeOut', 'Status']] = ["", "Đang ra"]
        df.to_csv(DB_FILE, index=False)
        log_message(f"UID {uid}: Chuyển trạng thái sang Đang ra, RetryCount: {df.loc[idx[-1], 'RetryCount']}")
        return jsonify({"status": "ok"})

    log_message(f"UID {uid}: Không tìm thấy, không ở trạng thái Đã vào, hoặc vượt quá số lần thử")
    return jsonify({"status": "error", "message": "Không tìm thấy UID đã vào hoặc vượt quá số lần thử"})

@app.route('/get_pending_uid_exit')
def get_pending_uid_exit():
    df = pd.read_csv(DB_FILE)
    pending = df[
        (df['Status'] == "Đang ra") &
        (df['LicensePlate'].notnull()) & (df['LicensePlate'] != "") &
        ((df['TimeOut'].isnull()) | (df['TimeOut'] == ""))
    ]
    if pending.empty:
        log_message("Không có UID chờ xử lý tại cổng ra")
        return jsonify({"uid": None})
    uid = str(pending.iloc[0]['UID'])
    log_message(f"UID chờ xử lý (cổng ra): {uid}")
    return jsonify({"uid": uid})

@app.route('/exit', methods=['POST'])
def exit_gate():
    data = request.get_json()
    uid = data.get('uid')
    plate_now_raw = data.get('plate', '').strip()
    plate_now = correct_plate(plate_now_raw)
    vehicle_type_now = data.get('vehicle_type', '').strip()
    time_out = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    df = pd.read_csv(DB_FILE)
    match = df[(df['UID'] == uid) & (df['Status'] == 'Đang ra')]

    if not match.empty:
        raw_plate_in = match.iloc[-1]['LicensePlate']
        plate_in = "UNKNOWN" if pd.isna(raw_plate_in) else correct_plate(str(raw_plate_in).strip())
        vehicle_type_in = match.iloc[-1]['VehicleType'] if pd.notna(match.iloc[-1]['VehicleType']) else ""
        retry_count = match.iloc[-1].get('RetryCount', 0)

        if (plate_now == plate_in and vehicle_type_now == vehicle_type_in):
            df.loc[match.index[-1], ['TimeOut', 'Status']] = [time_out, 'Đã ra']
            df.to_csv(DB_FILE, index=False)
            command_map[uid] = "open"
            log_message(f"UID {uid}: Đã ra, biển số khớp: {plate_now}, loại xe: {vehicle_type_now}")
            return jsonify({"status": "ok"})
        else:
            retry_count += 1
            mismatches = []
            if plate_now != plate_in:
                mismatches.append(f"biển số (nhập: {plate_in}, ra: {plate_now})")
            if vehicle_type_now != vehicle_type_in:
                mismatches.append(f"loại xe (nhập: {vehicle_type_in}, ra: {vehicle_type_now})")
            if retry_count >= 3:
                df.loc[match.index[-1], ['Status', 'RetryCount']] = ['Lỗi ra', retry_count]
                df.to_csv(DB_FILE, index=False)
                log_message(f"UID {uid}: Không khớp {', '.join(mismatches)}, vượt quá số lần thử ({retry_count}/3)")
                return jsonify({"status": "error", "message": f"Không khớp {', '.join(mismatches)} – đã vượt quá số lần thử"})
            else:
                df.loc[match.index[-1], ['Status', 'RetryCount']] = ['Đã vào', retry_count]
                df.to_csv(DB_FILE, index=False)
                log_message(f"UID {uid}: Không khớp {', '.join(mismatches)}, yêu cầu quét lại thẻ, thử lần {retry_count}/3")
                return jsonify({"status": "error", "message": f"Không khớp {', '.join(mismatches)} – vui lòng quét lại thẻ (lần {retry_count}/3)"})

    log_message(f"UID {uid}: Không hợp lệ hoặc không ở trạng thái Đang ra")
    return jsonify({"status": "error", "message": "UID không hợp lệ hoặc không ở trạng thái Đang ra"})

@app.route('/cancel_exit', methods=['POST'])
def cancel_exit():
    data = request.get_json()
    uid = data.get('uid')
    log_message(f"Hủy yêu cầu ra cho UID: {uid}")

    df = pd.read_csv(DB_FILE)
    idx = df[(df['UID'] == uid) & (df['Status'] == 'Đang ra')].index

    if not idx.empty:
        df.loc[idx[-1], 'Status'] = 'Lỗi ra'
        df.to_csv(DB_FILE, index=False)
        log_message(f"UID {uid}: Đã hủy yêu cầu ra")
        return jsonify({"status": "ok", "message": "Đã hủy yêu cầu ra"})

    log_message(f"UID {uid}: Không tìm thấy ở trạng thái Đang ra")
    return jsonify({"status": "error", "message": "Không tìm thấy UID ở trạng thái Đang ra"})

# ========== LỆNH MỞ BARRIER ==========

@app.route('/get_command')
def get_command():
    uid = request.args.get('uid')
    df = pd.read_csv(DB_FILE)
    row = df[df['UID'] == uid]
    if not row.empty and row.iloc[-1]['Status'] in ['Lỗi biển số', 'Lỗi ra']:
        if uid in command_map:
            command_map.pop(uid)
        log_message(f"UID {uid}: Trạng thái lỗi, trả về none")
        return "none"
    command = command_map.pop(uid, "none")
    log_message(f"UID {uid}: Lệnh trả về: {command}")
    return command

# ========== GIAO DIỆN ==========

@app.route('/data_table')
def data_table():
    if not os.path.exists(DB_FILE) or os.path.getsize(DB_FILE) == 0:
        log_message("Chưa có dữ liệu trong database")
        return "<h3>Chưa có dữ liệu</h3>"
    df = pd.read_csv(DB_FILE)
    return df.to_html(classes="table table-bordered", index=False, border=0)

@app.route('/list')
def list_data():
    log_message("Truy cập giao diện danh sách dữ liệu")
    return render_template_string("""
    <html>
    <head>
        <title>Smart Parking Log</title>
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
        <script src="https://code.jquery.com/jquery-3.6.0.min.js"></script>
        <style>
            body { padding: 20px; background: #f8f9fa; }
            h2 { margin-bottom: 20px; }
        </style>
    </head>
    <body>
        <h2>📄 Nhật ký Smart Parking</h2>
        <div id="data-table">Đang tải dữ liệu...</div>
        <script>
            function loadData() {
                $.get('/data_table', function(data) {
                    $('#data-table').html(data);
                });
            }
            loadData();
            setInterval(loadData, 3000);
        </script>
    </body>
    </html>
    """)

# ========== MAIN ==========

if __name__ == '__main__':
    log_message("Khởi động server Flask")
    app.run(host='0.0.0.0', port=5000)