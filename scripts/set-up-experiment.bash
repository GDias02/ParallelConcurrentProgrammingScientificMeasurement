#!/bin/bash
chmod +x run.sh scripts/*.bash

set -e

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

if [[ -f "$PROJECT_ROOT/.env" ]]; then
    source "$PROJECT_ROOT/.env"
else
    echo "[ERROR] .env file not found: $PROJECT_ROOT/.env"
    exit 1
fi

DB_DIR="${DB_DIR:-./db}"
DB_POST_PROCESSED="${DB_POST_PROCESSED:-$DB_DIR/processed_experiment_data.db}"
PYTHON_VERSION="${PYTHON_VERSION:-3.14.4}"

# 1. Create database directory
mkdir -p "$DB_DIR"
echo "[OK] Database directory ready: $DB_DIR"

# 2. Check OpenJDK
echo "Checking OpenJDK..."

if ! command -v java &> /dev/null; then
    echo "[ERROR] Java is not installed."
    exit 1
fi

JAVA_VM=$(java -XshowSettings:properties -version 2>&1 |
    awk -F '= ' '/java.vm.name =/ {print $2; exit}')

if [[ "$JAVA_VM" != *"OpenJDK"* || "$JAVA_VM" != *"Server VM"* ]]; then
    echo "[ERROR] OpenJDK HotSpot is required."
    echo "Detected: $JAVA_VM"
    exit 1
fi

echo "[OK] OpenJDK HotSpot detected: $JAVA_VM"

java -version

# 3. Check Gradle Wrapper
echo "Checking Gradle..."

if [ ! -f "./gradlew" ]; then
    echo "[ERROR] Gradle Wrapper not found."
    exit 1
fi

chmod +x ./gradlew

./gradlew --version

echo "[OK] Gradle Wrapper is working."

# 4. Check Python
echo "Checking Python..."

if ! command -v python3 &> /dev/null; then
    echo "[ERROR] Python 3 is not installed."
    exit 1
fi

INSTALLED_VERSION=$(python3 --version | awk '{print $2}')

if [ "$INSTALLED_VERSION" != "$PYTHON_VERSION" ]; then
    echo "[ERROR] Expected Python $PYTHON_VERSION, found $INSTALLED_VERSION"
    exit 1
fi

echo "[OK] Python $PYTHON_VERSION found."

echo "Installing Python requirements..."

REQUIREMENTS_FILE="$SCRIPT_DIR/requirements.txt"

if [[ ! -f "$REQUIREMENTS_FILE" ]]; then
    echo "[ERROR] Requirements file not found: $REQUIREMENTS_FILE"
    exit 1
fi

if ! python3 -m pip --version &> /dev/null; then
    echo "[ERROR] pip is not available for python3."
    exit 1
fi

if ! python3 -m pip install -r "$REQUIREMENTS_FILE"; then
    echo "[ERROR] Could not install Python requirements from $REQUIREMENTS_FILE"
    exit 1
fi

echo "[OK] Python requirements installed."

# 5. Initialize post-processed database
echo "Initializing post-processed database..."

./gradlew :db:initializeSchema --args="jdbc:sqlite:$DB_POST_PROCESSED"

echo "[OK] Post-processed database initialized: $DB_POST_PROCESSED"

# 6. Check PowerJoular and authenticate sudo
echo "Checking PowerJoular..."

if ! command -v powerjoular >/dev/null 2>&1; then
    echo "[ERROR] PowerJoular is not installed."
    exit 1
fi

if ! POWERJOULAR_VERSION_OUTPUT="$(powerjoular -v 2>&1)"; then
    echo "[ERROR] Could not determine the PowerJoular version."
    exit 1
fi

if [[ ! "$POWERJOULAR_VERSION_OUTPUT" =~ ^[[:space:]]*2\.0\.0[[:space:]]*$ ]]; then
    echo "[ERROR] PowerJoular 2.0.0 is required."
    echo "Detected: ${POWERJOULAR_VERSION_OUTPUT:-unknown}"
    exit 1
fi

echo "[OK] PowerJoular 2.0.0 found."
echo "Authenticating sudo for PowerJoular..."
echo "(This is needed to run PowerJoular in the background)"
sudo -v
echo "[OK] Sudo authentication ready."


# 7. Have Gradle 
echo "Running quick experiment..."
./scripts/run-experiment.bash quick
echo "[OK] Quick experiment completed."

# 8. User actions
echo "The orginical benchmark was ran with the following parameters"
echo "-------------------------"
echo "- Power Mode: Performance"
echo "- Screen Blank: Never"
echo "- Automatic Suspend: Off"
echo "-------------------------"
echo "- All comunications turned off (Wifi or Ethernet, Bluetooth...)"
echo "-------------------------"
echo "- No background processes/apps running (the only ones being: )"
echo "- App Updates (snap)"
echo "- Events and Tasks Reminders"
echo "- GNOME shell"
echo "- System Processes"
echo "- Term"
echo "-------------------------"
echo "You shouldn't touch the computer during the experiment" 
echo "The Experiment takes about a day and a half (36h) to run"
echo "-------------------------"
echo "In order to ensure reproducible results, the above parameters"
echo "should be configured in the same way as in your computer"
echo "-------------------------"
read -r -p "After ensuring all parameters above were met, press enter to continue or [Ctrl-C] to stop execution" 


# 7. Success
echo ""
echo "================================"
echo "All environment checks passed!"
echo "================================"
