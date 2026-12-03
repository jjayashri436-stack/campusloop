import os
import uuid
from datetime import datetime
from flask import Flask, jsonify, request, render_template
import supabase_db as db

app = Flask(__name__, template_folder='templates', static_folder='static')


def get_current_user():
    students = db.get_all('students')
    for stu in students:
        if stu.get('isCurrentUser'):
            return stu
    if students:
        db.update_row('students', 'id', students[0]['id'], {'isCurrentUser': True})
        students[0]['isCurrentUser'] = True
        return students[0]
    return None


# --- Static & Page Serving ---
@app.route('/')
def index():
    return render_template('index.html')


# --- Health & Supabase Status ---
@app.route('/api/health', methods=['GET'])
def health_check():
    """Reports server and Supabase connection status."""
    return jsonify({"success": True, "database": db.check_connection()})


# --- API Endpoints ---

@app.route('/api/colleges', methods=['GET'])
def get_colleges():
    """Returns the country -> city -> college hierarchy."""
    colleges_data = db.get_all('colleges')
    return jsonify({"success": True, "data": colleges_data})


@app.route('/api/stats', methods=['GET'])
def get_stats():
    """Returns platform high-level metrics."""
    students = db.get_all('students')
    skills = db.get_all('skills')
    requests_list = db.get_all('requests')
    colleges_data = db.get_all('colleges')

    total_colleges = 0
    for country in colleges_data:
        for city in country.get('cities', []):
            total_colleges += len(city.get('colleges', []))

    completed_exchanges = sum(1 for r in requests_list if r.get('status') == 'Completed') + 86

    return jsonify({
        "success": True,
        "stats": {
            "totalStudents": len(students) + 1420,
            "totalSkills": len(skills) + 2150,
            "totalColleges": total_colleges,
            "totalExchanges": completed_exchanges,
            "cost": "$0 Free Forever"
        }
    })


@app.route('/api/current-user', methods=['GET'])
def current_user_api():
    """Returns currently active user profile."""
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "message": "No active user found"}), 404
    return jsonify({"success": True, "user": user})


@app.route('/api/current-user/switch/<student_id>', methods=['POST'])
def switch_user(student_id):
    """Switch active user for testing peer-to-peer exchanges seamlessly."""
    students = db.get_all('students')
    target = next((s for s in students if s['id'] == student_id), None)
    if not target:
        return jsonify({"success": False, "message": "Student not found"}), 404

    for s in students:
        should_be_current = (s['id'] == student_id)
        if s.get('isCurrentUser') != should_be_current:
            db.update_row('students', 'id', s['id'], {'isCurrentUser': should_be_current})

    return jsonify({"success": True, "message": "Switched active student"})


@app.route('/api/current-user/update', methods=['POST'])
def update_profile():
    """Update current student profile."""
    payload = request.json or {}
    curr = get_current_user()
    if not curr:
        return jsonify({"success": False, "message": "No user to update"}), 404

    patch = {}
    for field in ['name', 'bio', 'college', 'city', 'country', 'department', 'year', 'avatar']:
        if field in payload and payload[field] is not None:
            patch[field] = payload[field]

    if 'skillsTaught' in payload and isinstance(payload['skillsTaught'], list):
        patch['skillsTaught'] = payload['skillsTaught']
    if 'skillsLearning' in payload and isinstance(payload['skillsLearning'], list):
        patch['skillsLearning'] = payload['skillsLearning']

    if patch:
        db.update_row('students', 'id', curr['id'], patch)
        curr.update(patch)

    # Sync studentName & college in skills owned by this user
    skills = db.get_all('skills')
    for sk in skills:
        if sk.get('studentId') == curr['id']:
            skill_patch = {
                'studentName': curr['name'],
                'college': curr['college'],
                'city': curr['city'],
                'country': curr['country'],
                'studentAvatar': curr.get('avatar', sk.get('studentAvatar', '')),
            }
            db.update_row('skills', 'id', sk['id'], skill_patch)

    return jsonify({"success": True, "user": curr, "message": "Profile updated successfully"})


@app.route('/api/students', methods=['GET'])
def get_students():
    """Filter and explore students."""
    students = db.get_all('students')
    current_user = get_current_user() or {}

    search = request.args.get('search', '').strip().lower()
    college = request.args.get('college', '').strip()
    city = request.args.get('city', '').strip()
    country = request.args.get('country', '').strip()
    department = request.args.get('department', '').strip()
    year = request.args.get('year', '').strip()
    scope = request.args.get('scope', 'all')
    exclude_self = request.args.get('exclude_self', 'false').lower() == 'true'

    filtered = []
    for s in students:
        if exclude_self and s.get('isCurrentUser'):
            continue

        if scope == 'same_campus' and current_user.get('college'):
            if s.get('college') != current_user.get('college'):
                continue
        elif scope == 'nearby' and current_user.get('city'):
            if s.get('city') != current_user.get('city') or s.get('college') == current_user.get('college'):
                continue
        elif scope == 'worldwide' and current_user.get('city'):
            if s.get('city') == current_user.get('city'):
                continue

        if college and s.get('college', '').lower() != college.lower():
            continue
        if city and s.get('city', '').lower() != city.lower():
            continue
        if country and s.get('country', '').lower() != country.lower():
            continue
        if department and department.lower() not in s.get('department', '').lower():
            continue
        if year and year.lower() not in s.get('year', '').lower():
            continue

        if search:
            combined = " ".join([
                s.get('name', ''),
                s.get('college', ''),
                s.get('department', ''),
                s.get('bio', ''),
                " ".join(s.get('skillsTaught', [])),
                " ".join(s.get('skillsLearning', []))
            ]).lower()
            if search not in combined:
                continue

        filtered.append(s)

    return jsonify({"success": True, "count": len(filtered), "data": filtered})


@app.route('/api/students/<student_id>', methods=['GET'])
def get_student_details(student_id):
    students = db.get_all('students')
    student = next((s for s in students if s['id'] == student_id), None)
    if not student:
        return jsonify({"success": False, "message": "Student not found"}), 404

    skills = db.get_all('skills')
    student_skills = [sk for sk in skills if sk.get('studentId') == student_id]

    return jsonify({
        "success": True,
        "student": student,
        "skills": student_skills
    })


@app.route('/api/skills', methods=['GET'])
def get_skills():
    """Explore and search skills."""
    skills = db.get_all('skills')
    current_user = get_current_user() or {}

    search = request.args.get('search', '').strip().lower()
    category = request.args.get('category', '').strip()
    level = request.args.get('level', '').strip()
    mode = request.args.get('mode', '').strip()
    scope = request.args.get('scope', 'all')
    college = request.args.get('college', '').strip()

    filtered = []
    for sk in skills:
        if scope == 'same_campus' and current_user.get('college'):
            if sk.get('college') != current_user.get('college'):
                continue
        elif scope == 'nearby' and current_user.get('city'):
            if sk.get('city') != current_user.get('city') or sk.get('college') == current_user.get('college'):
                continue
        elif scope == 'worldwide' and current_user.get('city'):
            if sk.get('city') == current_user.get('city'):
                continue

        if college and sk.get('college', '').lower() != college.lower():
            continue
        if category and category.lower() != 'all' and sk.get('category', '').lower() != category.lower():
            continue
        if level and level.lower() != 'all' and level.lower() not in sk.get('level', '').lower():
            continue
        if mode and mode.lower() != 'all' and mode.lower() not in sk.get('mode', '').lower():
            continue

        if search:
            combined = " ".join([
                sk.get('title', ''),
                sk.get('description', ''),
                sk.get('category', ''),
                sk.get('studentName', ''),
                sk.get('college', ''),
                " ".join(sk.get('topics', []))
            ]).lower()
            if search not in combined:
                continue

        filtered.append(sk)

    return jsonify({"success": True, "count": len(filtered), "data": filtered})


@app.route('/api/skills/upload', methods=['POST'])
def upload_skill():
    """Upload / register a new skill to teach."""
    payload = request.json or {}
    current_user = get_current_user()
    if not current_user:
        return jsonify({"success": False, "message": "User not authenticated"}), 401

    title = payload.get('title', '').strip()
    category = payload.get('category', '').strip()
    level = payload.get('level', 'Intermediate').strip()
    mode = payload.get('mode', 'Both (Online & Campus)').strip()
    description = payload.get('description', '').strip()
    topics_raw = payload.get('topics', [])
    duration = payload.get('duration', '45 mins / session').strip()
    availability = payload.get('availability', 'Flexible / On request').strip()
    prerequisites = payload.get('prerequisites', 'None').strip()

    if not title or not category or not description:
        return jsonify({"success": False, "message": "Title, category, and description are required"}), 400

    if isinstance(topics_raw, str):
        topics = [t.strip() for t in topics_raw.split('\n') if t.strip()]
    elif isinstance(topics_raw, list):
        topics = [str(t).strip() for t in topics_raw if str(t).strip()]
    else:
        topics = []

    new_skill = {
        "id": f"sk-{uuid.uuid4().hex[:8]}",
        "studentId": current_user['id'],
        "studentName": current_user['name'],
        "studentAvatar": current_user.get('avatar', ''),
        "college": current_user['college'],
        "city": current_user['city'],
        "country": current_user['country'],
        "title": title,
        "category": category,
        "level": level,
        "mode": mode,
        "duration": duration,
        "rating": 5.0,
        "reviewCount": 1,
        "description": description,
        "topics": topics if topics else ["Fundamentals & practical hands-on examples"],
        "prerequisites": prerequisites,
        "availability": availability,
        "featured": False,
        "createdAt": datetime.now().strftime("%Y-%m-%d")
    }

    db.insert_row('skills', new_skill)

    taught = list(current_user.get('skillsTaught', []))
    if title not in taught:
        taught.append(title)
        db.update_row('students', 'id', current_user['id'], {'skillsTaught': taught})

    return jsonify({"success": True, "skill": new_skill, "message": "Skill uploaded successfully!"})


@app.route('/api/skills/<skill_id>', methods=['DELETE'])
def delete_skill(skill_id):
    current_user = get_current_user()
    if not current_user:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    skills = db.get_all('skills')
    target = next((sk for sk in skills if sk['id'] == skill_id and sk.get('studentId') == current_user.get('id')), None)
    if not target:
        return jsonify({"success": False, "message": "Skill not found or unauthorized"}), 404

    db.delete_row('skills', 'id', skill_id, extra_filter={'studentId': current_user.get('id')})
    return jsonify({"success": True, "message": "Skill deleted successfully"})


@app.route('/api/requests', methods=['GET'])
def get_requests():
    """Get sent and received requests for current student."""
    current_user = get_current_user()
    if not current_user:
        return jsonify({"success": False, "message": "No active user"}), 404

    requests_list = db.get_all('requests')
    received = [r for r in requests_list if r.get('receiverId') == current_user['id']]
    sent = [r for r in requests_list if r.get('senderId') == current_user['id']]

    return jsonify({
        "success": True,
        "received": received,
        "sent": sent,
        "total": len(received) + len(sent)
    })


@app.route('/api/requests/send', methods=['POST'])
def send_request():
    """Send a learning request to another student."""
    payload = request.json or {}
    current_user = get_current_user()
    if not current_user:
        return jsonify({"success": False, "message": "Unauthorized"}), 401

    receiver_id = payload.get('receiverId')
    skill_id = payload.get('skillId')
    goal = payload.get('goal', '').strip()
    preferred_time = payload.get('preferredTime', '').strip()
    message = payload.get('message', '').strip()
    exchange_offer = payload.get('exchangeOffer', '').strip()

    if not receiver_id or not goal:
        return jsonify({"success": False, "message": "Receiver and learning goal are required"}), 400

    students = db.get_all('students')
    receiver = next((s for s in students if s['id'] == receiver_id), None)
    if not receiver:
        return jsonify({"success": False, "message": "Teacher not found"}), 404

    skills = db.get_all('skills')
    skill = next((sk for sk in skills if sk['id'] == skill_id), None)
    skill_title = skill['title'] if skill else "Skill Mentorship Exchange"

    new_request = {
        "id": f"req-{uuid.uuid4().hex[:8]}",
        "senderId": current_user['id'],
        "senderName": current_user['name'],
        "senderAvatar": current_user.get('avatar', ''),
        "senderCollege": current_user.get('college', ''),
        "senderDepartment": current_user.get('department', ''),
        "receiverId": receiver['id'],
        "receiverName": receiver['name'],
        "skillId": skill_id,
        "skillTitle": skill_title,
        "goal": goal,
        "preferredTime": preferred_time or "Mutually agreed time slot",
        "status": "Pending",
        "message": message or f"Hi {receiver['name']}! I would love to learn {skill_title} from you on CampusLoop.",
        "exchangeOffer": exchange_offer or f"Offers: {', '.join(current_user.get('skillsTaught', ['Peer Collaboration'])[:2])}",
        "createdAt": datetime.now().isoformat() + "Z",
        "exchangeLink": ""
    }

    db.insert_row('requests', new_request)
    return jsonify({"success": True, "request": new_request, "message": "Learning request sent successfully!"})


@app.route('/api/requests/<req_id>/status', methods=['PATCH'])
def update_request_status(req_id):
    """Update status of a request: Accepted, Declined, Completed, etc."""
    payload = request.json or {}
    new_status = payload.get('status')
    if new_status not in ['Pending', 'Accepted', 'Declined', 'Completed', 'Cancelled']:
        return jsonify({"success": False, "message": "Invalid status"}), 400

    requests_list = db.get_all('requests')
    target = next((r for r in requests_list if r['id'] == req_id), None)
    if not target:
        return jsonify({"success": False, "message": "Request not found"}), 404

    patch = {'status': new_status}
    if new_status == 'Accepted' and not target.get('exchangeLink'):
        patch['exchangeLink'] = f"meet.campusloop.org/room-{uuid.uuid4().hex[:6]}"

    db.update_row('requests', 'id', req_id, patch)
    target.update(patch)
    return jsonify({"success": True, "request": target, "message": f"Request marked as {new_status}"})


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"Starting CampusLoop server on http://localhost:{port}...")
    app.run(host='0.0.0.0', port=port, debug=False)
