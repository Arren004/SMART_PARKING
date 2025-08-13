import cv2
import easyocr
import requests
import time
import os
import numpy as np
from datetime import datetime

SERVER = "http://192.168.0.108:5000"  # Địa chỉ máy chạy server Flask
CAM_INDEX = 1                 # Thay đổi tùy camera
os.makedirs("images", exist_ok=True)
reader = easyocr.Reader(['en'])

# ✅ Hàm chuẩn hóa biển số
def correct_plate(plate):
    subs = {
        'O': '0', 'I': '1', 'L': '1', 'Z': '2',
        'S': '5', 'B': '8', 'J': '3', 'A': '1', 'Q': '0', 'G': '6'
    }
    return ''.join(subs.get(c, c) for c in plate.upper())

def get_uid_from_server():
    try:
        res = requests.get(f"{SERVER}/get_pending_uid")
        data = res.json()
        uid = data.get("uid")
        if uid is not None:
            print("📡 UID từ server:", uid)
        return uid
    except Exception as e:
        print("❌ Lỗi gọi server:", e)
        return None

def capture_image(uid):
    path = f"images/{uid}_in.jpg"
    print("📷 Mở camera...")
    cap = cv2.VideoCapture(CAM_INDEX)
    if not cap.isOpened():
        print("❌ Không mở được camera!")
        return None

    time.sleep(2)
    ret, frame = cap.read()
    cap.release()

    if ret:
        cv2.imwrite(path, frame)
        print(f"✅ Đã lưu ảnh: {path}")
        return path
    else:
        print("❌ Không chụp được ảnh")
        return None

def recognize_plate(path):
    img = cv2.imread(path)
    if img is None:
        return "UNKNOWN"

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.bilateralFilter(gray, 11, 17, 17)
    edged = cv2.Canny(blur, 30, 200)

    contours, _ = cv2.findContours(edged.copy(), cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:10]

    for c in contours:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.018 * peri, True)

        if len(approx) == 4:
            x, y, w, h = cv2.boundingRect(approx)
            plate_img = img[y:y+h, x:x+w]

            temp_path = "images/temp_plate.jpg"
            cv2.imwrite(temp_path, plate_img)

            result = reader.readtext(temp_path)
            

            full_plate = ''.join([
                ''.join(filter(str.isalnum, t[1])).upper()
                for t in result
            ])

            return full_plate if full_plate else "UNKNOWN"

    # fallback nếu không cắt được vùng biển
    result = reader.readtext(path)
   
    full_plate = ''.join([
        ''.join(filter(str.isalnum, t[1])).upper()
        for t in result
    ])
    return full_plate if full_plate else "UNKNOWN"

def detect_type(plate):
    cleaned = plate.replace("-", "").replace(" ", "")
    if len(cleaned) == 8:
        return "Ô tô"
    elif len(cleaned) == 9:
        return "Xe máy"
    else:
        return "Không rõ"

def send_result(uid, plate, vtype):
    data = {
        "uid": uid,
        "plate": plate,
        "vehicle_type": vtype
    }
    try:
        res = requests.post(f"{SERVER}/result", json=data)
        print(f"✅ Gửi kết quả UID {uid}: {res.json()}")
    except Exception as e:
        print("❌ Lỗi gửi kết quả:", e)

if __name__ == "__main__":
    print("🟢 Đang chạy hệ thống xử lý ảnh tự động...")
    last_uid = None

    while True:
        uid = get_uid_from_server()

        if uid and uid != last_uid:
            print(f"📥 Xử lý UID: {uid}")
            image_path = capture_image(uid)
            if not image_path:
                print("❌ Bỏ qua do lỗi camera")
                time.sleep(2)
                continue

            plate = recognize_plate(image_path)
            vtype = detect_type(plate)

            print(f"[RESULT] UID: {uid} – Plate: {plate} – {vtype}")

            send_result(uid, plate, vtype)

            last_uid = uid

        time.sleep(2)