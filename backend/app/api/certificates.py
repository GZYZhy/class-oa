"""证明开具：复用文书办理流程。"""
from ..models import CertificateRequest
from .document_requests import create_document_workflow

workflow = create_document_workflow(CertificateRequest)
router = workflow.router
ATTACH_DIR = workflow.ATTACH_DIR
RESULT_DIR = workflow.RESULT_DIR
student_files = workflow.student_files
_load_results = workflow.load_results
