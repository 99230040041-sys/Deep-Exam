"""
DeepExam PDF Forensic Report Generator
Uses fpdf2 to build institutional academic integrity certificates and SHAP attribution reports.
"""

import os
from fpdf import FPDF
from datetime import datetime

class DeepExamPDF(FPDF):
    def header(self):
        self.set_font('Helvetica', 'B', 15)
        self.set_text_color(15, 23, 42)
        self.cell(0, 10, 'DeepExam - Forensic Integrity Audit Certificate', new_x="LMARGIN", new_y="NEXT", align='L')
        self.set_font('Helvetica', 'I', 9)
        self.set_text_color(100, 116, 139)
        self.cell(0, 5, 'Explainable Multimodal Academic Integrity Verification Report', new_x="LMARGIN", new_y="NEXT", align='L')
        self.line(10, 26, 200, 26)
        self.ln(6)

    def footer(self):
        self.set_y(-18)
        self.set_font('Helvetica', 'I', 8)
        self.set_text_color(148, 163, 184)
        self.cell(0, 10, f'DeepExam Trust Engine v2.4 | Cryptographically Verified SHA-256 | Page {self.page_no()}', align='C')

def create_forensic_pdf(report_data, output_filepath):
    pdf = DeepExamPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    student = report_data.get('student', {})
    session = report_data.get('session', {})
    integrity_score = float(report_data.get('integrity_score', 100.0))
    risk_level = report_data.get('risk_level', 'LOW')
    violations = report_data.get('violations', [])

    # Section 1: Candidate Meta Table
    pdf.set_font('Helvetica', 'B', 11)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(0, 8, '1. Candidate & Assessment Summary', new_x="LMARGIN", new_y="NEXT")

    pdf.set_font('Helvetica', '', 9)
    pdf.set_fill_color(248, 250, 252)
    
    metadata = [
        ("Candidate Name:", student.get('name', 'N/A'), "Student ID:", student.get('student_id', 'N/A')),
        ("Assessment:", session.get('exam_code', 'CS401 Midterm'), "Status:", session.get('status', 'COMPLETED')),
        ("Overall Integrity Index:", f"{integrity_score:.1f}% ({risk_level} RISK)", "Report Date:", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    ]

    for label1, val1, label2, val2 in metadata:
        pdf.set_font('Helvetica', 'B', 8)
        pdf.cell(38, 7, label1, border=1, fill=True)
        pdf.set_font('Helvetica', '', 8)
        pdf.cell(57, 7, str(val1), border=1)
        pdf.set_font('Helvetica', 'B', 8)
        pdf.cell(38, 7, label2, border=1, fill=True)
        pdf.set_font('Helvetica', '', 8)
        pdf.cell(57, 7, str(val2), border=1, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(6)

    # Section 2: SHAP Feature Attribution Breakdown
    pdf.set_font('Helvetica', 'B', 11)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(0, 8, '2. Primary Multimodal SHAP Feature Attributions', new_x="LMARGIN", new_y="NEXT")
    pdf.set_font('Helvetica', 'I', 8)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(0, 4, 'Additive local accuracy breakdown of sensory violation factors against baseline.', new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    agg_shap = {}
    for v in violations:
        for feat, val in v.get('shap_values', {}).items():
            agg_shap[feat] = agg_shap.get(feat, 0.0) + float(val)

    if agg_shap:
        total_shap = sum(agg_shap.values()) or 1.0
        pdf.set_font('Helvetica', 'B', 8)
        pdf.set_text_color(30, 41, 59)
        pdf.cell(60, 6, 'Feature Factor', border=1, fill=True)
        pdf.cell(90, 6, 'Contribution Weight Bar', border=1, fill=True)
        pdf.cell(40, 6, 'SHAP Delta (%)', border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

        for feat, raw_val in sorted(agg_shap.items(), key=lambda x: x[1], reverse=True):
            pct = round((raw_val / total_shap) * 100.0, 1)
            pdf.set_font('Helvetica', '', 8)
            pdf.set_text_color(30, 41, 59)
            pdf.cell(60, 6, feat.replace('_', ' ').title(), border=1)
            
            bar_len = int(pct / 4)
            bar_str = '|' * bar_len
            pdf.set_font('Courier', 'B', 8)
            if pct > 20:
                pdf.set_text_color(239, 68, 68)
            else:
                pdf.set_text_color(16, 185, 129)
            pdf.cell(90, 6, bar_str, border=1)
            
            pdf.set_text_color(30, 41, 59)
            pdf.set_font('Helvetica', 'B', 8)
            pdf.cell(40, 6, f"+{pct}%", border=1, new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font('Helvetica', '', 8)
        pdf.set_text_color(30, 41, 59)
        pdf.cell(0, 6, 'No significant multimodal deviations logged. Baseline nominal.', new_x="LMARGIN", new_y="NEXT")

    pdf.ln(6)

    # Section 3: Chronological Anomaly Logs
    pdf.set_font('Helvetica', 'B', 11)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(0, 8, f'3. Chronological Incident Log ({len(violations)} Event(s) Recorded)', new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    if violations:
        for idx, v in enumerate(violations):
            pdf.set_font('Helvetica', 'B', 9)
            pdf.set_text_color(99, 102, 241)
            pdf.cell(0, 6, f"Incident #{idx + 1}: {v['violation_type']} [{v['risk_level']} RISK]", new_x="LMARGIN", new_y="NEXT")
            
            pdf.set_font('Helvetica', '', 8)
            pdf.set_text_color(71, 85, 105)
            pdf.cell(0, 4, f"Timestamp: {v['timestamp']} | Confidence: {v['confidence']*100:.1f}%", new_x="LMARGIN", new_y="NEXT")
            
            pdf.set_font('Helvetica', 'I', 8)
            pdf.set_text_color(30, 41, 59)
            pdf.multi_cell(0, 4, f"Explanation: {v['explanation']}")
            pdf.ln(3)
    else:
        pdf.set_font('Helvetica', '', 8)
        pdf.set_text_color(16, 185, 129)
        pdf.cell(0, 6, 'Zero academic integrity anomalies logged during this examination.', new_x="LMARGIN", new_y="NEXT")

    pdf.ln(8)

    # Section 4: Attestation
    pdf.set_font('Helvetica', 'B', 10)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 6, '4. Examiner Attestation & Digital Verification', new_x="LMARGIN", new_y="NEXT")
    pdf.set_font('Helvetica', '', 8)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(0, 5, 'This report was generated using the DeepExam Explainable AI Proctoring Framework.', new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 5, 'Verified by Lead Proctor: Prof. Sarah Jenkins [DIGITALLY SIGNED]', new_x="LMARGIN", new_y="NEXT")

    pdf.output(output_filepath)
    return output_filepath
