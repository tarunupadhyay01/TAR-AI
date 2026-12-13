import subprocess
import sys
import time

processes = []

try:
    print("Starting TAR AI Flask Server...")

    flask = subprocess.Popen([
        sys.executable, "-m", "flask",
        "--app", "app",
        "run", "--host", "127.0.0.1",
        "--port", "5000"
    ])
    processes.append(flask)

    time.sleep(2)

    print("Starting VISION Voice Server...")

    vision = subprocess.Popen([
        sys.executable, "-m", "hypercorn",
        "voice_server:app",
        "--bind", "127.0.0.1:8000"
    ])
    processes.append(vision)

    print("\nTAR AI: http://127.0.0.1:5000")
    print("VISION: ws://127.0.0.1:8000/voice")
    print("\nBoth servers are running. Press CTRL+C to stop.")

    while True:
        time.sleep(1)

except KeyboardInterrupt:
    print("\nStopping TAR AI...")

finally:
    for process in processes:
        process.terminate()

    for process in processes:
        process.wait()

    print("Both servers stopped.")