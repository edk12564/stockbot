import subprocess
import platform

# Create virtual environment
try:
    venv_dir=".venv"
    result = (subprocess.run(["python3", "-m", "venv", venv_dir], capture_output=True, text=True))
    if result.returncode == 0:
        print("Created virtual environment")
        print(f"To activate the environment run: `source {venv_dir}/bin/activate`")
    elif result.returncode == 1:
        print(result.stdout)
        print(f"Problem installing venv, Try running: python3 -m venv {venv_dir}")


    # Install uv
    if platform.system().lower() == 'linux' or platform.system().lower() == 'macos':
        print('installing uv for linux/macos...')
        result = subprocess.call(['bash', 'setup.sh'])
    elif platform.system().lower() == 'windows':
        print('installing uv for windows...')
        result = subprocess.call(['powershell', 'setup.ps1'])

except subprocess.CalledProcessError as e:
    print(f"Subprocess failed with error code {e.returncode}:")
    print(e.stderr)



