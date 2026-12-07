import time
from collections import deque
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# =====================================================================
# UNIFIED IN-MEMORY DATA STORE
# =====================================================================

# --- Section 1 & 4 Mappings ---
user_roles = {
    "alice": {"Developer"},
    "bob": {"Tester"},
    "charlie": {"TechLead"},
    "vp_user": {"VP_Engineering"},
}

role_permissions = {
    "Developer": {"code:read", "code:push", "doc:edit"},
    "Tester": {"code:read", "test:execute", "doc:read"},
    "TechLead": {"prod:deploy", "repo:delete", "doc:edit"},
    "VP_Engineering": {"strategy:view", "budget:approve"},
    "DB_Admin": {"db:read", "db:drop_table"},
}

# TechLead inherits Developer permissions; Developer inherits Tester permissions
role_hierarchy = {
    "TechLead": {"Developer"},
    "Developer": {"Tester"},
    "Tester": set(),
    "VP_Engineering": set(),
    "DB_Admin": set()
}

sod_conflicts = {
    ("Developer", "Tester"),
    ("TechLead", "DB_Admin"),
    ("CodeAuthor", "CodeReviewer")
}

# --- Section 2 & 4 ReBAC Graph ---
rebac_graph = {
    # Subjects to Teams / Roles
    "alice": [
        ("member_of", "Frontend_Team"),
        ("shared_with", "Test_Plan.pdf")
    ],
    "bob": [
        ("member_of", "QA_Team")
    ],
    "charlie": [
        ("manages", "Engineering_Dept"),
        ("direct_viewer", "Budget_2026.xlsx")
    ],

    # Department to Teams
    "Engineering_Dept": [
        ("contains_team", "Frontend_Team"),
        ("contains_team", "QA_Team")
    ],

    # Teams to Projects
    "Frontend_Team": [
        ("owns", "Project_Phoenix")
    ],
    "QA_Team": [
        ("owns", "Project_Nebula")
    ],

    # Projects to Resources
    "Project_Phoenix": [
        ("contains", "Design_Doc.pdf")
    ],
    "Project_Nebula": [
        ("contains", "Budget_2026.xlsx")
    ]
}

# --- Section 3 JIT Store ---
active_jit_elevations = {}

# --- Section 5 ACL Store & Resource Mappings ---
resource_role_requirements = {
    "ProductionDB": {"TechLead", "DB_Admin"},
    "SourceRepository": {"Developer", "TechLead"},
    "Document_101.pdf": {"Developer", "Tester"},
}

def reset_section5_state():
    """Seeds clean, isolated data structures for Section 5 tests."""
    return {
        "rbac_users": {
            "alice": {"Developer"},
            "bob": {"Tester"},
            "charlie": {"TechLead"}
        },
        "acl_resources": {
            "Doc_Alpha.pdf": {"alice": ["READ", "WRITE"], "bob": ["READ"]},
            "Doc_Beta.pdf": {"alice": ["READ"], "charlie": ["READ", "WRITE"]},
            "Doc_Gamma.pdf": {"alice": ["READ", "WRITE"], "bob": ["READ"], "charlie": ["READ"]}
        }
    }

s5_data = reset_section5_state()


# =====================================================================
# HELPER FUNCTIONS
# =====================================================================

def get_effective_roles(role: str) -> set:
    """Recursively resolves all inherited roles via hierarchy."""
    roles = {role}
    for child in role_hierarchy.get(role, set()):
        roles.update(get_effective_roles(child))
    return roles

def get_effective_permissions_for_user(user: str):
    """Calculates direct, inherited, and total permissions for a user."""
    direct_roles = user_roles.get(user, set())
    all_roles = set()
    for r in direct_roles:
        all_roles.update(get_effective_roles(r))

    direct_perms = set()
    for r in direct_roles:
        direct_perms.update(role_permissions.get(r, set()))

    total_perms = set()
    for r in all_roles:
        total_perms.update(role_permissions.get(r, set()))

    inherited_perms = total_perms - direct_perms
    return list(direct_roles), list(direct_perms), list(inherited_perms), list(total_perms)


# =====================================================================
# ROUTES
# =====================================================================

@app.route("/")
def home():
    return render_template("index.html")


# ---------------------------------------------------------------------
# SECTION 1: THE 4 STAGES OF RBAC
# ---------------------------------------------------------------------

@app.route("/api/rbac/flat", methods=["POST"])
def flat_rbac_check():
    data = request.get_json() or {}
    user = data.get("user", "").lower()
    permission = data.get("permission", "")

    assigned_roles = user_roles.get(user, set())
    for role in assigned_roles:
        if permission in role_permissions.get(role, set()):
            return jsonify({
                "stage": "Stage 1: Flat RBAC",
                "status": "ALLOWED",
                "user": user,
                "matched_role": role,
                "permission": permission,
                "explanation": f"User '{user}' has role '{role}', which explicitly grants '{permission}'."
            }), 200

    return jsonify({
        "stage": "Stage 1: Flat RBAC",
        "status": "DENIED",
        "user": user,
        "permission": permission,
        "explanation": f"User '{user}' assigned roles {list(assigned_roles)} do not contain '{permission}'."
    }), 403


@app.route('/api/rbac/hierarchical', methods=['POST'])
def hrbac_check():
    data = request.get_json() or {}
    user = data.get('user', '').lower()
    requested_perm = data.get('permission', '')

    assigned_roles, direct_perms, inherited_perms, effective_perms = get_effective_permissions_for_user(user)
    is_allowed = requested_perm in effective_perms

    explanation = (
        f"User '{user}' possesses '{requested_perm}' through role hierarchy." 
        if is_allowed else 
        f"User '{user}' does NOT possess '{requested_perm}'."
    )

    return jsonify({
        "stage": "Stage 2: Hierarchical RBAC",
        "user": user,
        "assigned_roles": assigned_roles,
        "direct_permissions": direct_perms,
        "inherited_permissions": inherited_perms,
        "effective_permissions": effective_perms,
        "allowed": is_allowed,
        "status": "ALLOWED" if is_allowed else "DENIED",
        "explanation": explanation
    }), (200 if is_allowed else 403)


@app.route("/api/rbac/sod", methods=["POST"])
def sod_check():
    data = request.get_json() or {}
    proposed_roles = set(data.get("roles", []))

    for r1 in proposed_roles:
        for r2 in proposed_roles:
            if (r1, r2) in sod_conflicts or (r2, r1) in sod_conflicts:
                return jsonify({
                    "stage": "Stage 3: Constrained RBAC (SoD)",
                    "status": "BLOCKED",
                    "conflict_detected": [r1, r2],
                    "explanation": f"Security Violation! Roles '{r1}' and '{r2}' cannot be assigned together."
                }), 400

    return jsonify({
        "stage": "Stage 3: Constrained RBAC (SoD)",
        "status": "APPROVED",
        "assigned_roles": list(proposed_roles),
        "explanation": "No Separation of Duty conflicts detected."
    }), 200


@app.route("/api/rbac/symmetric", methods=["POST"])
def symmetric_audit():
    data = request.get_json() or {}
    resource = data.get("resource", "")

    authorized_roles = resource_role_requirements.get(resource, set())
    
    # Audit all users whose direct or inherited roles overlap with authorized roles
    users_with_access = []
    for u, roles in user_roles.items():
        user_effective_roles = set()
        for r in roles:
            user_effective_roles.update(get_effective_roles(r))
        if user_effective_roles.intersection(authorized_roles):
            users_with_access.append(u)

    return jsonify({
        "stage": "Stage 4: Symmetric RBAC",
        "status": "AUDIT_COMPLETE",
        "target_resource": resource,
        "authorized_roles": list(authorized_roles),
        "users_with_access": users_with_access,
        "explanation": f"Audit performed from the perspective of resource '{resource}'."
    }), 200


# ---------------------------------------------------------------------
# SECTION 2: BEYOND TRADITIONAL RBAC (ReBAC & ABAC)
# ---------------------------------------------------------------------

@app.route("/api/rebac/check", methods=["POST"])
def rebac_check():
    data = request.get_json() or {}
    subject = data.get("user", "").lower()
    target_resource = data.get("resource", "")

    queue = deque([(subject, [subject])])
    visited = {subject}
    traversal_path = []
    found = False

    while queue:
        current_node, path = queue.popleft()

        if current_node == target_resource:
            found = True
            traversal_path = path
            break

        for relationship, neighbor in rebac_graph.get(current_node, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, path + [f"({relationship}) -> {neighbor}"]))

    if found:
        return jsonify({
            "model": "ReBAC",
            "status": "ALLOWED",
            "user": subject,
            "target_resource": target_resource,
            "relationship_path": traversal_path,
            "explanation": f"Access granted! Path: {' '.join(traversal_path)}"
        }), 200

    return jsonify({
        "model": "ReBAC",
        "status": "DENIED",
        "user": subject,
        "target_resource": target_resource,
        "relationship_path": [],
        "explanation": f"Access denied. No graph relationship path connects '{subject}' to '{target_resource}'."
    }), 403


@app.route("/api/abac/check", methods=["POST"])
def abac_check():
    data = request.get_json() or {}
    dept = data.get("department")
    encrypted = data.get("is_encrypted", False)
    whitelisted_ip = data.get("is_whitelisted_ip", False)
    hour = data.get("hour", 0)

    failed_rules = []
    if dept != "Finance":
        failed_rules.append("Department must be 'Finance'")
    if not encrypted:
        failed_rules.append("Device must be encrypted")
    if not whitelisted_ip:
        failed_rules.append("Connection must originate from whitelisted IP")
    if not (9 <= hour <= 17):
        failed_rules.append(f"Current hour ({hour}:00) is outside business hours (09:00 - 17:00)")

    if failed_rules:
        return jsonify({
            "model": "ABAC",
            "status": "DENIED",
            "failed_attributes": failed_rules,
            "explanation": "Access denied due to policy attribute violations."
        }), 403

    return jsonify({
        "model": "ABAC",
        "status": "ALLOWED",
        "explanation": "Access granted! All runtime contextual guardrails satisfied."
    }), 200


# ---------------------------------------------------------------------
# SECTION 3: PoLP & JIT ELEVATION
# ---------------------------------------------------------------------

@app.route("/api/polp/check", methods=["POST"])
def polp_check():
    data = request.get_json() or {}
    user = data.get("user", "").lower()
    action = data.get("action", "")

    roles = user_roles.get(user, set())
    has_standing = any(action in role_permissions.get(r, set()) for r in roles)

    if has_standing:
        return jsonify({
            "status": "ALLOWED", 
            "access_type": "Standing Privilege", 
            "message": f"Action '{action}' approved via standing role."
        }), 200

    return jsonify({
        "status": "DENIED",
        "access_type": "PoLP Enforced",
        "explanation": f"PoLP Guardrail: User '{user}' has no standing privilege to perform '{action}'."
    }), 403


@app.route("/api/jit/request", methods=["POST"])
def request_jit():
    data = request.get_json() or {}
    user = data.get("user", "").lower()
    duration = int(data.get("duration_seconds", 10))

    expiration_time = time.time() + duration
    active_jit_elevations[user] = expiration_time

    return jsonify({
        "status": "ELEVATED",
        "user": user,
        "temporary_role": "DB_Admin",
        "duration": f"{duration}s",
        "explanation": f"JIT Elevation granted to '{user}' for {duration} seconds."
    }), 200


@app.route("/api/jit/execute", methods=["POST"])
def execute_jit_action():
    data = request.get_json() or {}
    user = data.get("user", "").lower()
    action = data.get("action", "")

    expiration_time = active_jit_elevations.get(user, 0)
    time_remaining = expiration_time - time.time()

    if time_remaining > 0:
        return jsonify({
            "status": "ALLOWED",
            "access_type": "JIT Temporary Privilege",
            "seconds_remaining": round(time_remaining, 1),
            "explanation": f"Action '{action}' APPROVED! JIT Window active ({round(time_remaining, 1)}s left)."
        }), 200

    if user in active_jit_elevations:
        del active_jit_elevations[user]

    return jsonify({
        "status": "DENIED",
        "access_type": "JIT Expired / Inactive",
        "explanation": f"Action '{action}' REJECTED! No active JIT elevation window found for '{user}'."
    }), 403


# ---------------------------------------------------------------------
# SECTION 4: HYBRID ONION ARCHITECTURE
# ---------------------------------------------------------------------

@app.route("/api/hybrid/pipeline", methods=["POST"])
def hybrid_pipeline():
    data = request.get_json() or {}
    user = data.get("user", "").lower()
    perm = data.get("permission", "")
    resource = data.get("resource", "")
    abac_ctx = data.get("abac_ctx", {})

    log = []

    # Filter 1: RBAC Check
    _, _, _, effective_perms = get_effective_permissions_for_user(user)
    if perm not in effective_perms:
        log.append(f"❌ [Layer 1 - RBAC Failed]: User '{user}' lacks permission '{perm}'")
        return jsonify({"status": "DENIED", "failed_at_layer": "Layer 1: RBAC", "log": log}), 403
    log.append(f"✅ [Layer 1 - RBAC Passed]: Functional Role Verified for '{user}'")

    # Filter 2: ReBAC Check
    queue = deque([user])
    visited = {user}
    path_found = False
    while queue:
        curr = queue.popleft()
        if curr == resource:
            path_found = True
            break
        for rel, neighbor in rebac_graph.get(curr, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append(neighbor)

    if not path_found:
        log.append(f"❌ [Layer 2 - ReBAC Failed]: No relationship path connects '{user}' to '{resource}'")
        return jsonify({"status": "DENIED", "failed_at_layer": "Layer 2: ReBAC", "log": log}), 403
    log.append(f"✅ [Layer 2 - ReBAC Passed]: Graph Relationship Verified to '{resource}'")

    # Filter 3: ABAC Check
    if not abac_ctx.get("is_encrypted") or not abac_ctx.get("is_whitelisted_ip"):
        log.append("❌ [Layer 3 - ABAC Failed]: Unsafe environmental context (Device or IP check failed)")
        return jsonify({"status": "DENIED", "failed_at_layer": "Layer 3: ABAC", "log": log}), 403
    log.append("✅ [Layer 3 - ABAC Passed]: Runtime Environmental Context Verified")

    return jsonify({"status": "ALLOWED", "pipeline_result": "SUCCESS", "log": log}), 200


# =====================================================================
# SECTION 5: RBAC VS ACL DATA STORE & ISOLATED STATE
# =====================================================================

def init_section5_state():
    """Initializes isolated test data for Section 5."""
    return {
        "rbac_users": {
            "alice": {"Developer"},
            "bob": {"Tester"},
            "charlie": {"TechLead"}
        },
        "acl_resources": {
            "Doc_Alpha.pdf": {"alice": ["READ", "WRITE"], "bob": ["READ"]},
            "Doc_Beta.pdf": {"alice": ["READ"], "charlie": ["READ", "WRITE"]},
            "Doc_Gamma.pdf": {"alice": ["READ", "WRITE"], "bob": ["READ"], "charlie": ["READ"]}
        }
    }

s5_data = init_section5_state()


# =====================================================================
# SECTION 5 ROUTES
# =====================================================================

@app.route("/api/section5/acl/check", methods=["POST"])
def check_section5_acl():
    data = request.get_json() or {}
    user = data.get("user", "").lower()
    resource = data.get("resource", "")
    action = data.get("action", "").upper()

    file_acl = s5_data["acl_resources"].get(resource, {})
    user_permissions = file_acl.get(user, [])

    if action in user_permissions:
        return jsonify({
            "model": "ACL",
            "status": "ALLOWED",
            "explanation": f"Explicit ACL entry grants '{user}' '{action}' on '{resource}'."
        }), 200

    return jsonify({
        "model": "ACL",
        "status": "DENIED",
        "explanation": f"User '{user}' lacks explicit '{action}' permission in ACL for '{resource}'."
    }), 403


@app.route("/api/section5/revoke_alice", methods=["POST"])
def section5_revoke_alice():
    global s5_data
    data = request.get_json() or {}
    method = data.get("method", "rbac").lower()

    if method == "acl":
        updated_count = 0
        resources_scanned = 0

        for doc, acl in s5_data["acl_resources"].items():
            resources_scanned += 1
            if "alice" in acl:
                del acl["alice"]
                updated_count += 1

        return jsonify({
            "method": "ACL Revocation",
            "operations": updated_count,
            "resources_scanned": resources_scanned,
            "explanation": f"ACL Sweep Complete: Scanned {resources_scanned} files and updated {updated_count} ACL entries."
        }), 200
    else:
        old_roles = s5_data["rbac_users"].get("alice", set())
        s5_data["rbac_users"]["alice"] = set()

        return jsonify({
            "method": "RBAC Revocation",
            "operations": 1,
            "explanation": f"RBAC Revocation Complete: Cleared user-to-role mapping in 1 operation (Revoked: {list(old_roles)})."
        }), 200


@app.route("/api/section5/reset", methods=["POST"])
def section5_reset():
    global s5_data
    s5_data = init_section5_state()
    return jsonify({
        "status": "RESET_COMPLETE",
        "explanation": "Section 5 state successfully re-initialized."
    }), 200


if __name__ == "__main__":
    app.run(debug=True, port=5000)