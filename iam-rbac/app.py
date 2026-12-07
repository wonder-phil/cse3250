from flask import Flask, jsonify, request, render_template_string
import jwt
import datetime
import uuid

app = Flask(__name__)

SECRET_KEY = "super_secure_secret_key_that_is_32bytes_long!"
ISSUER = "flask-rtr-demo"

# Set of used refresh token JTIs to simulate rotation invalidation/blacklist
used_refresh_jtis = set()

HTML_PAGE = """
<!DOCTYPE html>
<html>
<head>
    <title>Live JWT Refresh & Rotation Demo</title>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; padding: 25px; background: #18181b; color: #f4f4f5; }
        .controls { margin-bottom: 20px; }
        button { padding: 12px 20px; font-weight: bold; font-size: 14px; cursor: pointer; margin-right: 10px; border-radius: 6px; border: none; transition: 0.2s; }
        .btn-main { background: #3b82f6; color: white; }
        .btn-main:hover { background: #2563eb; }
        .btn-test { background: #10b981; color: white; }
        .btn-test:hover { background: #059669; }
        .btn-refresh { background: #8b5cf6; color: white; }
        .btn-refresh:hover { background: #7c3aed; }
        
        .badge { padding: 4px 10px; border-radius: 4px; font-weight: bold; display: inline-block; }
        .badge-active { background: #064e3b; color: #34d399; border: 1px solid #059669; }
        .badge-expired { background: #7f1d1d; color: #fca5a5; border: 1px solid #dc2626; }
        
        .card { background: #27272a; padding: 18px; border-radius: 10px; margin-top: 15px; border: 1px solid #3f3f46; transition: background 0.5s ease; }
        .flash { background: #065f46 !important; } /* Highlight effect on refresh */
        
        pre { background: #09090b; padding: 12px; border-radius: 6px; color: #38bdf8; overflow-x: auto; font-size: 13px; }
        .raw-token { word-break: break-all; color: #a1a1aa; font-size: 12px; }
        
        #api-log { padding: 10px; background: #09090b; border-left: 4px solid #3b82f6; margin-top: 15px; font-family: monospace; }
    </style>
</head>
<body>
    <h1>🔐 Live JWT & Refresh Token Rotation (RTR)</h1>
    
    <div class="controls">
        <button class="btn-main" onclick="login()">1. Initial Login (Get Tokens)</button>
        <button class="btn-test" onclick="testProtectedApi()">2. Test Protected API</button>
        <button class="btn-refresh" onclick="refreshTokens()">3. Rotate & Refresh Tokens</button>
    </div>

    <div>
        <strong>Access Token Status: </strong>
        <span id="status-badge" class="badge badge-expired">NO TOKEN</span>
        <span id="timer-display" style="margin-left: 10px;">--</span>
    </div>

    <div id="api-log">Console output will appear here...</div>

    <div class="card" id="access-card">
        <h3>🔑 Access Token (Expires in 10s)</h3>
        <p class="raw-token" id="access-encoded">None</p>
        <h4>Decoded Payload Claims:</h4>
        <pre id="access-decoded">{}</pre>
    </div>

    <div class="card" id="refresh-card">
        <h3>🔄 Refresh Token (Single-Use Rotation)</h3>
        <p class="raw-token" id="refresh-encoded">None</p>
        <h4>Decoded Payload Claims:</h4>
        <pre id="refresh-decoded">{}</pre>
    </div>

    <script>
        let currentAccessToken = "";
        let currentRefreshToken = "";
        let countdownInterval = null;
        let expiresAtEpoch = 0;

        async function login() {
            log("Sending POST /login request...");
            const res = await fetch('/login', { method: 'POST' });
            const data = await res.json();
            handleTokenResponse(data, "Initial login successful! Access token minted with 10s expiration.");
        }

        async function testProtectedApi() {
            if (!currentAccessToken) {
                log("❌ No Access Token present. Login first!", "red");
                return;
            }
            log("Calling GET /protected with Access Token...");
            const res = await fetch('/protected', {
                headers: { 'Authorization': 'Bearer ' + currentAccessToken }
            });
            const data = await res.json();
            if (res.ok) {
                log("✅ API SUCCESS: " + data.message, "#34d399");
            } else {
                log("❌ API FAILED (401): " + data.error + ". Hit 'Rotate & Refresh Tokens'!", "#fca5a5");
            }
        }

        async function refreshTokens() {
            if (!currentRefreshToken) {
                log("❌ No Refresh Token available!", "red");
                return;
            }
            log("Sending POST /refresh with current Refresh Token...");
            const res = await fetch('/refresh', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ refresh_token: currentRefreshToken })
            });
            const data = await res.json();
            
            if (!res.ok) {
                log("❌ REFRESH REJECTED: " + data.error, "#fca5a5");
                return;
            }

            handleTokenResponse(data, "🔄 ROTATION SUCCESS: Old refresh token invalidated. Brand-new token pair issued!");
        }

        function handleTokenResponse(data, successMessage) {
            currentAccessToken = data.access_token.encoded;
            currentRefreshToken = data.refresh_token.encoded;
            expiresAtEpoch = data.access_token.decoded.exp;

            document.getElementById('access-encoded').innerText = currentAccessToken;
            document.getElementById('access-decoded').innerText = JSON.stringify(data.access_token.decoded, null, 2);

            document.getElementById('refresh-encoded').innerText = currentRefreshToken;
            document.getElementById('refresh-decoded').innerText = JSON.stringify(data.refresh_token.decoded, null, 2);

            log(successMessage, "#34d399");
            flashUI();
            startTimer();
        }

        function startTimer() {
            if (countdownInterval) clearInterval(countdownInterval);

            countdownInterval = setInterval(() => {
                const nowSec = Math.floor(Date.now() / 1000);
                const secondsLeft = expiresAtEpoch - nowSec;

                const badge = document.getElementById('status-badge');
                const timer = document.getElementById('timer-display');

                if (secondsLeft > 0) {
                    badge.className = "badge badge-active";
                    badge.innerText = "ACTIVE";
                    timer.innerText = `⏱️ Expires in ${secondsLeft}s`;
                } else {
                    badge.className = "badge badge-expired";
                    badge.innerText = "EXPIRED";
                    timer.innerText = "🚨 Access Token Expired!";
                    clearInterval(countdownInterval);
                }
            }, 500);
        }

        function flashUI() {
            const cards = document.querySelectorAll('.card');
            cards.forEach(card => {
                card.classList.add('flash');
                setTimeout(() => card.classList.remove('flash'), 600);
            });
        }

        function log(msg, color = "#38bdf8") {
            const logBox = document.getElementById('api-log');
            logBox.style.borderColor = color;
            logBox.innerText = `[${new Date().toLocaleTimeString()}] ${msg}`;
        }
    </script>
</body>
</html>
"""

def mint_access_token(user_id):
    now = datetime.datetime.now(datetime.timezone.utc)
    exp = now + datetime.timedelta(seconds=10)  # Short-lived: 10 Seconds
    
    payload = {
        "sub": str(user_id),
        "iss": ISSUER,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "token_type": "access",
        "role": "admin"
    }
    encoded = jwt.encode(payload, SECRET_KEY, algorithm="HS256")
    return {"encoded": encoded, "decoded": payload}

def mint_refresh_token(user_id):
    now = datetime.datetime.now(datetime.timezone.utc)
    exp = now + datetime.timedelta(days=7)      # Long-lived: 7 Days
    
    payload = {
        "sub": str(user_id),
        "iss": ISSUER,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),               # Unique ID for Rotation
        "token_type": "refresh"
    }
    encoded = jwt.encode(payload, SECRET_KEY, algorithm="HS256")
    return {"encoded": encoded, "decoded": payload}

@app.route('/')
def home():
    return render_template_string(HTML_PAGE)

@app.route('/login', methods=['POST'])
def login():
    access = mint_access_token(user_id=1)
    refresh = mint_refresh_token(user_id=1)
    return jsonify({"access_token": access, "refresh_token": refresh})

@app.route('/protected', methods=['GET'])
def protected():
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return jsonify({"error": "Missing token"}), 401
    
    token = auth_header.split(" ")[1]
    try:
        decoded = jwt.decode(token, SECRET_KEY, algorithms=["HS256"], issuer=ISSUER)
        if decoded.get("token_type") != "access":
            return jsonify({"error": "Invalid token type"}), 400
        return jsonify({"message": f"Hello User {decoded['sub']}! You accessed secret data."})
    except jwt.ExpiredSignatureError:
        return jsonify({"error": "Access Token Expired"}), 401
    except jwt.InvalidTokenError:
        return jsonify({"error": "Invalid Token"}), 401

@app.route('/refresh', methods=['POST'])
def refresh():
    data = request.get_json()
    token_to_refresh = data.get("refresh_token")

    try:
        decoded = jwt.decode(token_to_refresh, SECRET_KEY, algorithms=["HS256"], issuer=ISSUER)
        
        if decoded.get("token_type") != "refresh":
            return jsonify({"error": "Not a refresh token"}), 400
            
        jti = decoded.get("jti")
        
        # --- REUSE DETECTION (Refresh Token Rotation) ---
        if jti in used_refresh_jtis:
            return jsonify({"error": "SECURITY ALERT: Token already used! Breach detected."}), 401
        
        # Mark current refresh token as USED
        used_refresh_jtis.add(jti)

        # Issue BRAND-NEW Access Token and BRAND-NEW Refresh Token
        user_id = decoded.get("sub")
        new_access = mint_access_token(user_id)
        new_refresh = mint_refresh_token(user_id)

        return jsonify({"access_token": new_access, "refresh_token": new_refresh})

    except jwt.ExpiredSignatureError:
        return jsonify({"error": "Refresh token expired"}), 401
    except jwt.InvalidTokenError:
        return jsonify({"error": "Invalid token"}), 401

if __name__ == '__main__':
    app.run(debug=True, port=5000)