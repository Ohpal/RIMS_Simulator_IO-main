#!/usr/bin/env python3
"""
NMEA UDP Broadcast Listener
브로드캐스트 IP/포트에서 NMEA 데이터를 수신하여 로그를 표시합니다.

사용법:
    python nmea_listener.py --ip 192.168.1.255 --port 10110
    python nmea_listener.py --ip 255.255.255.255 --port 10110 --log output.log
"""

import socket
import argparse
import sys
from datetime import datetime


# NMEA Sentence 타입 설명
SENTENCE_TYPES = {
    "GGA": "GPS Fix Data",
    "GLL": "Geographic Position",
    "GSA": "GPS DOP and Active Satellites",
    "GSV": "Satellites in View",
    "RMC": "Recommended Minimum Navigation",
    "VTG": "Track Made Good and Ground Speed",
    "ZDA": "Time & Date",
    "HDT": "Heading True",
    "HDG": "Heading, Deviation & Variation",
    "ROT": "Rate of Turn",
    "MWV": "Wind Speed and Angle",
    "DBT": "Depth Below Transducer",
    "DPT": "Depth of Water",
    "MTW": "Mean Temperature of Water",
    "VHW": "Water Speed and Heading",
    "MDA": "Meteorological Composite",
    "XDR": "Transducer Measurement",
    "TTM": "Tracked Target Message",
    "TLL": "Target Latitude and Longitude",
    "OSD": "Own Ship Data",
}

# ANSI 색상 코드
COLOR_RESET = "\033[0m"
COLOR_TIME = "\033[90m"       # 회색
COLOR_TALKER = "\033[36m"     # 시안
COLOR_TYPE = "\033[33m"       # 노란색
COLOR_DATA = "\033[37m"       # 흰색
COLOR_DESC = "\033[90m"       # 회색
COLOR_ERROR = "\033[31m"      # 빨간색
COLOR_OK = "\033[32m"         # 녹색
COLOR_HEADER = "\033[1;34m"   # 파란 볼드


def verify_checksum(sentence: str) -> bool:
    """NMEA 체크섬 검증"""
    if "*" not in sentence:
        return False
    try:
        data, checksum_str = sentence.strip().split("*")
        data = data.lstrip("$!")
        calculated = 0
        for ch in data:
            calculated ^= ord(ch)
        return calculated == int(checksum_str, 16)
    except (ValueError, IndexError):
        return False


def parse_nmea_line(raw: str) -> dict:
    """NMEA 문장을 파싱하여 딕셔너리로 반환"""
    sentence = raw.strip()
    if not sentence.startswith(("$", "!")):
        return {"valid": False, "raw": sentence}

    checksum_ok = verify_checksum(sentence)

    # $ 또는 ! 제거 후 필드 분리
    body = sentence[1:]
    if "*" in body:
        body = body.split("*")[0]
    fields = body.split(",")

    talker_id = fields[0][:2] if len(fields[0]) >= 5 else fields[0][:2]
    sentence_type = fields[0][2:] if len(fields[0]) >= 5 else fields[0]
    description = SENTENCE_TYPES.get(sentence_type, "Unknown")

    return {
        "valid": True,
        "raw": sentence,
        "talker": talker_id,
        "type": sentence_type,
        "description": description,
        "fields": fields[1:],
        "checksum_ok": checksum_ok,
    }


def format_log_line(parsed: dict, use_color: bool = True) -> str:
    """파싱된 NMEA 데이터를 로그 라인으로 포맷"""
    now = datetime.now().strftime("%H:%M:%S.%f")[:-3]

    if not parsed["valid"]:
        if use_color:
            return f"{COLOR_TIME}{now}{COLOR_RESET} {COLOR_ERROR}[INVALID]{COLOR_RESET} {parsed['raw']}"
        return f"{now} [INVALID] {parsed['raw']}"

    cksum = "OK" if parsed["checksum_ok"] else "FAIL"
    data_str = ",".join(parsed["fields"])

    if use_color:
        cksum_color = COLOR_OK if parsed["checksum_ok"] else COLOR_ERROR
        return (
            f"{COLOR_TIME}{now}{COLOR_RESET} "
            f"{COLOR_TALKER}{parsed['talker']}{COLOR_RESET} "
            f"{COLOR_TYPE}{parsed['type']:<3}{COLOR_RESET} "
            f"{cksum_color}[{cksum}]{COLOR_RESET} "
            f"{COLOR_DESC}{parsed['description']:<35}{COLOR_RESET} "
            f"{COLOR_DATA}{data_str}{COLOR_RESET}"
        )
    return f"{now} {parsed['talker']} {parsed['type']:<3} [{cksum}] {parsed['description']:<35} {data_str}"


def is_local_address(ip: str) -> bool:
    """주어진 IP가 로컬 인터페이스에 할당된 주소인지 확인"""
    if ip in ("0.0.0.0", "255.255.255.255", ""):
        return True
    # 브로드캐스트 주소 (x.x.x.255 등)도 로컬로 간주
    if ip.endswith(".255"):
        return True
    try:
        # 실제 로컬 바인드가 가능한지 테스트
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        test_sock.bind((ip, 0))
        test_sock.close()
        return True
    except OSError:
        return False


def create_udp_socket(bind_ip: str, port: int) -> socket.socket:
    """UDP 수신용 소켓 생성"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    # SO_REUSEPORT가 지원되는 플랫폼에서는 설정
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass

    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind((bind_ip, port))
    return sock


def main():
    parser = argparse.ArgumentParser(description="NMEA UDP Broadcast Listener")
    parser.add_argument("--ip", required=True, help="브로드캐스트 IP (예: 192.168.1.255)")
    parser.add_argument("--port", type=int, required=True, help="수신 포트 (예: 10110)")
    parser.add_argument("--log", type=str, default=None, help="로그 파일 경로 (선택)")
    parser.add_argument("--no-color", action="store_true", help="색상 출력 비활성화")
    parser.add_argument("--raw", action="store_true", help="원본 NMEA 문장만 출력")
    parser.add_argument("--filter", type=str, default=None, help="특정 sentence 타입만 표시 (예: GGA,RMC)")
    args = parser.parse_args()

    use_color = not args.no_color and sys.stdout.isatty()
    type_filter = set(args.filter.upper().split(",")) if args.filter else None
    log_file = open(args.log, "a", encoding="utf-8") if args.log else None

    # 헤더 출력
    if use_color:
        print(f"\n{COLOR_HEADER}{'=' * 70}")
        print(f"  NMEA Listener  |  {args.ip}:{args.port}")
        print(f"{'=' * 70}{COLOR_RESET}\n")
    else:
        print(f"\n{'=' * 70}")
        print(f"  NMEA Listener  |  {args.ip}:{args.port}")
        print(f"{'=' * 70}\n")

    if type_filter:
        print(f"  필터: {', '.join(type_filter)}\n")
    if log_file:
        print(f"  로그 파일: {args.log}\n")

    # 지정 IP로 바인드 시도, 실패하면 안내 메시지와 함께 종료
    if not is_local_address(args.ip):
        err = use_color and COLOR_ERROR or ""
        rst = use_color and COLOR_RESET or ""
        print(f"{err}[ERROR] {args.ip}는 이 PC에 할당된 IP가 아닙니다.{rst}")
        print(f"  해결: 네트워크 어댑터에 보조 IP로 {args.ip}를 추가하세요.")
        print(f"  (관리자 CMD) netsh interface ip add address \"어댑터이름\" {args.ip} 255.255.255.0")
        sys.exit(1)

    try:
        sock = create_udp_socket(args.ip, args.port)
    except OSError as e:
        print(f"{COLOR_ERROR if use_color else ''}[ERROR] 소켓 생성 실패: {e}{COLOR_RESET if use_color else ''}")
        sys.exit(1)

    print(f"  수신 대기 중... (Ctrl+C로 종료)\n")

    count = 0
    try:
        while True:
            data, _ = sock.recvfrom(4096)
            lines = data.decode("ascii", errors="replace").strip().splitlines()

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                if args.raw:
                    print(line)
                    if log_file:
                        log_file.write(f"{datetime.now().isoformat()} {line}\n")
                    continue

                parsed = parse_nmea_line(line)

                # 필터 적용
                if type_filter and parsed["valid"] and parsed["type"] not in type_filter:
                    continue

                output = format_log_line(parsed, use_color)
                print(output)
                count += 1

                if log_file:
                    log_file.write(format_log_line(parsed, use_color=False) + "\n")
                    log_file.flush()

    except KeyboardInterrupt:
        print(f"\n\n  총 {count}개의 NMEA 문장 수신 완료.\n")
    finally:
        sock.close()
        if log_file:
            log_file.close()


if __name__ == "__main__":
    main()