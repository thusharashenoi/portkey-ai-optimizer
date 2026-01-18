#!/usr/bin/env python3
"""
Simple HTTP server that serves the UI and handles pipeline API requests.
"""

import http.server
import json
import os
import subprocess
import threading
from urllib.parse import urlparse, parse_qs

# Fixed timings for pipeline (as requested - Portkey logs contain actual app data)
FIXED_USERNAME = "akhilmmenon666"
FIXED_FROM_DATE = "2026-01-17T13:23:00Z"
FIXED_TO_DATE = "2026-01-17T13:26:00Z"


class PipelineHandler(http.server.SimpleHTTPRequestHandler):
    """HTTP handler that serves static files and handles pipeline API."""
    
    def do_GET(self):
        """Handle GET requests."""
        parsed = urlparse(self.path)
        
        if parsed.path == '/api/run-pipeline':
            self.run_pipeline()
        elif parsed.path == '/api/status':
            self.get_status()
        else:
            # Serve static files
            super().do_GET()
    
    def run_pipeline(self):
        """Trigger the full pipeline."""
        self.send_response(200)
        self.send_header('Content-type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        
        # Start pipeline in background thread
        def run():
            try:
                # Run the pipeline with fixed timings
                result = subprocess.run(
                    [
                        'python3', 'pipeline.py',
                        FIXED_USERNAME,
                        '--from-date', FIXED_FROM_DATE,
                        '--to-date', FIXED_TO_DATE
                    ],
                    capture_output=True,
                    text=True,
                    cwd=os.path.dirname(os.path.abspath(__file__))
                )
                print(f"Pipeline completed with exit code: {result.returncode}")
                if result.stdout:
                    print(result.stdout)
                if result.stderr:
                    print(result.stderr)
            except Exception as e:
                print(f"Pipeline error: {e}")
        
        thread = threading.Thread(target=run)
        thread.start()
        
        response = {
            "status": "started",
            "message": f"Pipeline started for user {FIXED_USERNAME}",
            "from_date": FIXED_FROM_DATE,
            "to_date": FIXED_TO_DATE
        }
        self.wfile.write(json.dumps(response).encode())
    
    def get_status(self):
        """Check if output files exist."""
        self.send_response(200)
        self.send_header('Content-type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        
        base_dir = os.path.dirname(os.path.abspath(__file__))
        dashboard_exists = os.path.exists(os.path.join(base_dir, 'dashboard_insights.json'))
        historical_exists = os.path.exists(os.path.join(base_dir, 'historical_prompts.json'))
        
        response = {
            "dashboard_insights": dashboard_exists,
            "historical_prompts": historical_exists,
            "ready": dashboard_exists and historical_exists
        }
        self.wfile.write(json.dumps(response).encode())


def run_server(port=8080):
    """Start the server."""
    handler = PipelineHandler
    with http.server.HTTPServer(('', port), handler) as httpd:
        print(f"🚀 Server running at http://localhost:{port}")
        print(f"   API endpoint: http://localhost:{port}/api/run-pipeline")
        print(f"   Fixed timings: {FIXED_FROM_DATE} to {FIXED_TO_DATE}")
        httpd.serve_forever()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', '-p', type=int, default=8080)
    args = parser.parse_args()
    run_server(args.port)
