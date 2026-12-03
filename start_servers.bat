@echo off
rem Starts the Offcut engine (port 8000) and web app (port 3000). Ctrl+C stops both.
rem Same as: node scripts\dev.mjs   (add --prod to serve a production build)
cd /d "%~dp0"
node scripts\dev.mjs %*
