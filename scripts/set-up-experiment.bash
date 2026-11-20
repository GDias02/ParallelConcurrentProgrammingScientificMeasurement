#!/bin/bash

set -e

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

DB_DIR="./db"
PYTHON_VERSION="3.14.4"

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

# 4. Make sure PowerJoular is available on PATH
echo "Checking PowerJoular..."

if ! command -v powerjoular &> /dev/null; then
    echo "[ERROR] PowerJoular is not available on PATH."
    echo "Install it from: https://github.com/joular/powerjoular/releases/tag/2.0.0-rc-1"
    echo "It should be the deb package for amd64 with glibc 2.35"
    exit 1
fi

if ! POWERJOULAR_VERSION_OUTPUT="$(powerjoular -v 2>&1)"; then
    echo "[ERROR] PowerJoular version check failed."
    echo "Output: $POWERJOULAR_VERSION_OUTPUT"
    exit 1
fi

POWERJOULAR_VERSION="$(echo "$POWERJOULAR_VERSION_OUTPUT" | grep -Eo '[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z]+)*' | head -n 1)"

if [ "$POWERJOULAR_VERSION" != "2.0.0" ]; then
    echo "[ERROR] PowerJoular 2.0.0 is required."
    echo "Detected version: ${POWERJOULAR_VERSION:-unknown}"
    echo "Install it from: https://github.com/joular/powerjoular/releases/tag/2.0.0-rc-1"
    echo "It should be the deb package for amd64 with glibc 2.35"
    exit 1
fi

echo "[OK] PowerJoular 2.0.0 detected: $(command -v powerjoular)"

# 5. Initialize database schema
echo "Initializing database schema..."

./gradlew :db:initializeSchema

echo "[OK] Database schema initialized."


# Success
echo ""
echo "================================"
echo "All environment checks passed!"
echo "================================"
