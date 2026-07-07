# Đặc tả Thiết kế: Truy vấn Song song Hindsight Recall (Parallel Hindsight Recall)

## 1. Mục tiêu
Tối ưu hóa thời gian phản hồi (latency) của dịch vụ AI Responder bằng cách gửi đồng thời (parallelize) các yêu cầu truy xuất Hindsight Recall từ 3 nguồn lưu trữ tri thức (`vendor_bank`, `cust_bank`, `exp_bank`). Giải pháp này giúp loại bỏ độ trễ mạng tích lũy do việc gọi tuần tự (sequential blocking) các API mạng gây ra.

---

## 2. Giải pháp kỹ thuật

### 2.1 Cấu hình luồng xử lý song song với ThreadPoolExecutor
Cập nhật hàm `respond_to_requirement` trong tệp [ai_responder.py](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py):

* **Khai báo thư viện chuẩn**:
  ```python
  from concurrent.futures import ThreadPoolExecutor, as_completed
  ```

* **Mã nguồn triển khai**:
  ```python
  results = []
  banks_to_query = [vendor_bank, cust_bank, exp_bank]
  
  with ThreadPoolExecutor(max_workers=len(banks_to_query)) as executor:
      future_to_bank = {
          executor.submit(self._call_hindsight_recall, query_text, b_id): b_id
          for b_id in banks_to_query
      }
      
      for future in as_completed(future_to_bank):
          b_id = future_to_bank[future]
          try:
              recall_data = future.result()
              b_results = recall_data.get("results", [])
              results.extend(b_results)
              logs_list.append(f"  - Tìm kiếm trong bank '{b_id}' hoàn thành: Lấy về {len(b_results)} kết quả.")
          except Exception as e:
              if "404" in str(e) or "not found" in str(e).lower():
                  logs_list.append(f"  - Bank '{b_id}' chưa tồn tại (bỏ qua).")
                  continue
              logs_list.append(f"  - LỖI truy vấn bank '{b_id}': {str(e)}")
              print(f"Recall failed for bank {b_id}: {str(e)}")
  ```

### 2.2 Đảm bảo an toàn luồng (Thread-Safety)
* **Urllib**: Đối tượng `urllib.request` là an toàn khi gọi từ nhiều luồng khác nhau vì mỗi tác vụ trong pool sẽ khởi tạo và thực thi một kết nối HTTP riêng biệt.
* **SQLAlchemy**: Việc ghi log hoặc cập nhật thuộc tính cơ sở dữ liệu trên thực thể `requirement` sẽ chỉ diễn ra tại luồng chính (Main Thread) sau khi các luồng con trong pool đã kết thúc và trả lại kết quả (kết quả được lưu trữ trong danh sách `results` cục bộ). Điều này bảo toàn nguyên vẹn tính an toàn luồng của SQLAlchemy session.

---

## 3. Kế hoạch kiểm thử & Xác minh

### 3.1 Unit Test
* Đảm bảo bộ kiểm thử tích hợp `test_phase5_ai_responder.py` chạy qua thành công.
* Bổ sung một test case cụ thể chứng minh việc gọi song song nhiều bank hoạt động chính xác mà không gặp lỗi thread-lock.

### 3.2 Manual Verification
* Phân tích lại một dự án thầu từ giao diện và theo dõi thời gian phản hồi thực tế cùng với nhật ký log tiến trình đối chiếu.
