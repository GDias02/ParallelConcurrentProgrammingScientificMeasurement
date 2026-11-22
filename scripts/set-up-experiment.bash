#!/bin/bash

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

# 5. Initialize post-processed database
echo "Initializing post-processed database..."

./gradlew :db:initializeSchema --args="jdbc:sqlite:$DB_POST_PROCESSED"

echo "[OK] Post-processed database initialized: $DB_POST_PROCESSED"

# 6. Authenticate sudo and run quick experiment
echo "Authenticating sudo..."
sudo -v
echo "[OK] Sudo authentication ready."

echo "Running quick experiment..."
./scripts/run-experiment.bash quick
echo "[OK] Quick experiment completed. Cache built."

# 7. Success
echo ""
echo "================================"
echo "All environment checks passed!"
echo "================================"
