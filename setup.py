import subprocess
import platform

def main():
    # Create virtual environment
    try:
        venv_dir=".venv"
        result = (subprocess.run(["python3", "-m", "venv", venv_dir], capture_output=True, text=True))
        # success
        if result.returncode == 0:
            print("Created virtual environment")
            print(f"To activate the environment run: `source {venv_dir}/bin/activate`")
        # failure
        elif result.returncode == 1:
            print(result.stdout)
            print(f"Problem installing venv, Try running: python3 -m venv {venv_dir}")

        os=platform.system().lower()
        # Install uv
        if os == 'linux' or os == 'darwin':
            print('installing uv for linux/macos...')
            result = subprocess.call(['bash', 'setup.sh'])
        elif os == 'windows':
            print('installing uv for windows...')
            result = subprocess.call(['powershell', 'setup.ps1'])

    except subprocess.CalledProcessError as e:
        print(f"Subprocess failed with error code {e.returncode}:")
        print(e.stderr)

if __name__ == "__main__":
    main()



