import cv2
import easyocr
import requests
import time
import os
import numpy as np
import re
from datetime import datetime

SERVER = "http://172.20.10.3:5000"
CAM_INDEX = 1
os.makedirs("images_exit", exist_ok=True)
reader = easyocr.Reader(['en'])

# ✅ Sửa thông minh các ký tự dễ bị OCR nhận sai
def smart_correct_plate(plate):
    plate = plate.upper()
    subs = {'O': '0', 'I': '1', 'L': '1', 'Z': '2', 'S': '5', 'B': '8', 'A': '1', 'Q': '0', 'G': '6','T':'1'}
    plate = ''.join(subs.get(c, c) for c in plate)

    # Nếu dạng là "29[1|3|V|Z|7]..." thì sửa ký tự thứ 3 thành Y
    if re.match(r"^29[13VZ7][0-9A-Z]{5,6}$", plate):
        plate = plate[:2] + 'Y' + plate[3:]
    return plate

def get_uid_from_server():
    try:
        res = requests.get(f"{SERVER}/get_pending_uid_exit", timeout=5)
        data = res.json()
        uid = data.get("uid")
        if uid is not None:
            print(f"📡 UID từ server (cổng ra): {uid}")
            with open("exit_log.txt", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now()} - UID chờ xử lý (cổng ra): {uid}\n")
        return uid
    except Exception as e:
        print(f"❌ Lỗi gọi server: {e}")
        with open("exit_log.txt", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now()} - Lỗi gọi server: {e}\n")
        return None

def capture_image(uid):
    for attempt in range(3):
        path = f"images_exit/{uid}_out_{attempt}.jpg"
        print(f"📷 Mở camera (thử {attempt + 1}/3)...")
        with open("exit_log.txt", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now()} - Mở camera (thử {attempt + 1}/3)\n")
        cap = cv2.VideoCapture(CAM_INDEX)
        if not cap.isOpened():
            print(f"❌ Không mở được camera (thử {attempt + 1}/3)")
            with open("exit_log.txt", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now()} - Không mở được camera\n")
            time.sleep(1)
            continue
        print(f"📷 Kiểm tra trạng thái camera: {cap.get(cv2.CAP_PROP_FRAME_COUNT)}")
        time.sleep(2)
        ret, frame = cap.read()
        cap.release()
        if ret and frame is not None:
            cv2.imwrite(path, frame)
            print(f"✅ Đã lưu ảnh: {path}")
            with open("exit_log.txt", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now()} - Đã lưu ảnh: {path}\n")
            return path
        else:
            print(f"❌ Không chụp được ảnh (thử {attempt + 1}/3)")
            with open("exit_log.txt", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now()} - Không chụp được ảnh (thử {attempt + 1}/3)\n")
            time.sleep(1)
    print(f"❌ Bỏ qua UID {uid} do lỗi camera")
    with open("exit_log.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now()} - Bỏ qua UID {uid} do lỗi camera\n")
    return None

def recognize_plate(image_path, uid):
    img = cv2.imread(image_path)
    if img is None:
        print(f"❌ Không đọc được ảnh: {image_path}")
        return "UNKNOWN"

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8,8))
    enhanced = clahe.apply(gray)
    sharpened = cv2.filter2D(enhanced, -1, np.array([[0, -1, 0], [-1, 5,-1], [0, -1, 0]]))
    resized = cv2.resize(sharpened, None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR)

    result = reader.readtext(resized)
    full_plate = ''.join([''.join(filter(str.isalnum, t[1])).upper() for t in result])
    return full_plate if full_plate else "UNKNOWN"

def detect_type(plate):
    cleaned = plate.replace("-", "").replace(" ", "")
    if len(cleaned) == 8:
        return "Ô tô"
    elif len(cleaned) == 9:
        return "Xe máy"
    else:
        print(f"⚠️ Độ dài biển số không hợp lệ: {len(cleaned)}")
        return "Không rõ"

def send_result(uid, plate, vtype):
    data = {
        "uid": uid,
        "plate": plate,
        "vehicle_type": vtype
    }
    try:
        res = requests.post(f"{SERVER}/exit", json=data, timeout=5)
        response = res.json()
        print(f"✅ Gửi kết quả UID {uid}: {response}")
        with open("exit_log.txt", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now()} - Gửi kết quả UID {uid}: {response}\n")
        if response.get("status") == "ok":
            return True
        elif "vượt quá số lần thử" in response.get("message", "").lower():
            return response.get("message")
        return False
    except Exception as e:
        print(f"❌ Lỗi gửi kết quả: {e}")
        return False

def main_loop():
    print("🚪 Hệ thống xử lý biển số tại CỔNG RA đang chạy...")
    with open("exit_log.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now()} - Hệ thống khởi động\n")
    processed_success = set()
    max_processed = 1000
    last_uid = None
    last_failure_time = 0
    timeout_seconds = 30

    while True:
        if last_uid and (time.time() - last_failure_time) > timeout_seconds:
            print(f"⏳ Timeout UID {last_uid} sau {timeout_seconds} giây, bỏ qua")
            last_uid = None

        uid = get_uid_from_server()

        if uid and uid != last_uid and uid not in processed_success:
            print(f"📥 Xử lý UID: {uid}")
            image_path = capture_image(uid)
            if not image_path:
                print("❌ Bỏ qua do lỗi camera")
                last_uid = uid
                last_failure_time = time.time()
                time.sleep(2)
                continue

            plate = recognize_plate(image_path, uid)
            vtype = detect_type(plate)
            fixed_plate = smart_correct_plate(plate)

            print(f"[RESULT] UID: {uid} – Plate: {fixed_plate} – {vtype}")
            with open("exit_log.txt", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now()} - [RESULT] UID: {uid} – Plate: {fixed_plate} – {vtype}\n")

            result = send_result(uid, fixed_plate, vtype)

            if result is True:
                print("✅ Xử lý thành công")
                processed_success.add(uid)
                if len(processed_success) > max_processed:
                    processed_success.clear()
            elif isinstance(result, str) and "vượt quá số lần thử" in result.lower():
                print("❌ UID đã vượt quá số lần thử, bỏ qua luôn")
                processed_success.add(uid)
            else:
                print("⚠️ Xử lý thất bại, chờ quét lại")
                last_uid = uid
                last_failure_time = time.time()

            last_uid = None
        time.sleep(2)

if __name__ == "__main__":
    main_loop()
