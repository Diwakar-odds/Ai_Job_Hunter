import subprocess
import sys

def main():
    print("🚀 Starting AI Job Hunter (Bot + Daemon) together...")
    try:
        # Start both processes
        p1 = subprocess.Popen([sys.executable, "src/chat_bot.py"])
        p2 = subprocess.Popen([sys.executable, "src/daemon.py"])
        
        # Wait for them to finish (they run forever)
        p1.wait()
        p2.wait()
    except KeyboardInterrupt:
        print("\n🛑 Shutting down both processes safely...")
        p1.terminate()
        p2.terminate()
        p1.wait()
        p2.wait()
        print("✅ Shutdown complete.")

if __name__ == "__main__":
    main()
