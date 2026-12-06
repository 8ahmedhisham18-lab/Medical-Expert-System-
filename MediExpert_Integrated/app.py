from flask import Flask, jsonify, render_template, request
from inference_engine import InferenceEngine

app = Flask(__name__)
engine = InferenceEngine()

@app.get('/')
def home():
    return render_template('index.html')

@app.get('/api/health')
def health():
    return jsonify({'status':'ok','application':'MediExpert','conditions_loaded':engine.get_condition_count(),'symptoms_loaded':len(engine.get_symptoms())})

@app.get('/api/symptoms')
def symptoms():
    return jsonify({'symptoms':engine.get_symptoms(),'categories':engine.get_categories()})

@app.post('/api/evaluate')
def evaluate():
    body = request.get_json(silent=True) or {}
    selected = body.get('symptoms', [])
    if not isinstance(selected, list):
        return jsonify({'error':'الأعراض لازم تكون قائمة.'}), 400
    try:
        return jsonify(engine.evaluate(selected))
    except ValueError as exc:
        return jsonify({'error':str(exc)}), 400

@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith('/api/'):
        return jsonify({'error':'المسار المطلوب غير موجود.'}), 404
    return 'الصفحة غير موجودة', 404

if __name__ == '__main__':
    print('MediExpert يعمل محليًا على http://127.0.0.1:5000')
    print(f'تم تحميل {engine.get_condition_count()} مدخلًا من قاعدة المعرفة و{len(engine.get_symptoms())} عرضًا.')
    app.run(host='127.0.0.1', port=5000, debug=False)
