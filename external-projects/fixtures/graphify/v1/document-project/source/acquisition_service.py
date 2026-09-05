class AcquisitionService:
    def start(self, request):
        if not request.is_approved:
            raise ValueError("request must be approved")
        return {"status": "started", "audit": True}
