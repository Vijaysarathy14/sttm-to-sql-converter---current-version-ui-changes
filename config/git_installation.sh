#!/bin/bash

echo "Updating Packages"
apt-get update

echo "Installing Git"
apt-get install -y --no-install-recommends git build-essential


echo "Removing cached packages"
apt-get clean && rm -rf /var/lib/apt/lists/*

echo "Verifying Git installation"
git --version

echo "Verifying build essentials installation"
gcc --version

echo "Git installation completed successfully."
