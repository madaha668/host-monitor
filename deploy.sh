#!/bin/bash

# LAN Host Monitor - Deployment Script
# This script helps deploy the application on a Linux host

set -e

echo "================================================"
echo "LAN Host Monitor - Deployment Script"
echo "================================================"
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if Docker is installed
if ! command -v docker &> /dev/null; then
    echo -e "${RED}Error: Docker is not installed${NC}"
    echo "Please install Docker first:"
    echo "  curl -fsSL https://get.docker.com -o get-docker.sh"
    echo "  sudo sh get-docker.sh"
    exit 1
fi

# Check if Docker Compose is installed
if ! command -v docker-compose &> /dev/null; then
    echo -e "${YELLOW}Warning: docker-compose is not installed${NC}"
    echo "Attempting to use 'docker compose' instead..."
    COMPOSE_CMD="docker compose"
else
    COMPOSE_CMD="docker-compose"
fi

echo -e "${GREEN}✓ Docker is installed${NC}"
echo ""

# Get deployment directory
DEPLOY_DIR="${1:-/opt/lan-monitor}"
echo "Deployment directory: $DEPLOY_DIR"

# Create directory if it doesn't exist
if [ ! -d "$DEPLOY_DIR" ]; then
    echo "Creating deployment directory..."
    sudo mkdir -p "$DEPLOY_DIR"
    sudo chown $USER:$USER "$DEPLOY_DIR"
fi

# Create database directory
mkdir -p "$DEPLOY_DIR/database"
chmod 755 "$DEPLOY_DIR/database"

echo -e "${GREEN}✓ Directories created${NC}"
echo ""

# Check if app is already running
if docker ps | grep -q lan-monitor; then
    echo -e "${YELLOW}Application is already running${NC}"
    read -p "Do you want to stop and rebuild? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo "Stopping existing container..."
        cd "$DEPLOY_DIR"
        $COMPOSE_CMD down
    else
        echo "Exiting..."
        exit 0
    fi
fi

# Build and start
cd "$DEPLOY_DIR"
echo "Building Docker image..."
$COMPOSE_CMD build

echo ""
echo "Starting container..."
$COMPOSE_CMD up -d

echo ""
echo -e "${GREEN}✓ Application deployed successfully!${NC}"
echo ""

# Wait for container to be healthy
echo "Waiting for application to start..."
sleep 5

# Check if container is running
if docker ps | grep -q lan-monitor; then
    echo -e "${GREEN}✓ Container is running${NC}"
    
    # Get server IP
    SERVER_IP=$(hostname -I | awk '{print $1}')
    
    echo ""
    echo "================================================"
    echo -e "${GREEN}Deployment Complete!${NC}"
    echo "================================================"
    echo ""
    echo "Access your LAN Monitor at:"
    echo -e "  ${GREEN}http://${SERVER_IP}:5000${NC}"
    echo "  ${GREEN}http://localhost:5000${NC}"
    echo ""
    echo "Useful commands:"
    echo "  View logs:    docker logs -f lan-monitor"
    echo "  Stop app:     cd $DEPLOY_DIR && $COMPOSE_CMD down"
    echo "  Restart app:  cd $DEPLOY_DIR && $COMPOSE_CMD restart"
    echo "  Update app:   cd $DEPLOY_DIR && $COMPOSE_CMD up -d --build"
    echo ""
    echo "Database location: $DEPLOY_DIR/database/hosts.db"
    echo ""
else
    echo -e "${RED}✗ Container failed to start${NC}"
    echo "Check logs with: docker logs lan-monitor"
    exit 1
fi
