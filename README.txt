RUN ON LAPTOP
1. Install Tesseract OCR (Windows: UB Mannheim installer) and add its folder to PATH.
2. pip install -r requirements.txt
3. streamlit run app.py

DEPLOY FREE
Upload everything in this folder (including .streamlit) to a GitHub repository,
open share.streamlit.io, pick the repository, main file app.py, click Deploy.
packages.txt installs Tesseract there.

DEMO (register exactly as): Test User, date of birth 2000-01-01
- samples/assignment.pdf as Passport  -> rejected
- samples/expired_passport.png        -> rejected
- passport.png, id_proof.png          -> accepted; generate Travel Pass
- visa.png, then plan a trip to Singapore -> generate Trip QR

LIMITS
- Checks the content of a document, not government authenticity.
- Online data in travelpass.db can be erased on restart: register again before the demo.
- Use sample documents only.
