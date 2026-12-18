# Test and verification record

## Automated backend tests
The backend test suite currently contains six integration tests:
1. Health endpoint.
2. Organization registration, JWT login and authenticated profile.
3. Zone, vehicle, violation, challan and payment workflow; invalid payment amount rejected.
4. Unauthorized access and invalid zone type rejected.
5. PDF, QR image, evidence upload/list, dispute submission and dispute resolution.
6. Cross-organization record access blocked.

Run `pytest -q` from the backend folder. The test run in the project-authoring environment completed with **6 passed**. The environment emitted Python 3.13 `datetime.utcnow()` deprecation warnings; they do not cause test failures and should be removed in the next maintenance pass.

## Frontend static validation
JSX source was parsed with TypeScript compiler in no-emit mode. A full Vite production build was not run in the authoring environment because package downloads/network access were unavailable. Run `npm install` and `npm run build` locally before submission.

## Manual acceptance checklist
- [ ] Create organization/admin account.
- [ ] Sign out and sign in again.
- [ ] Create campus, private and public zones.
- [ ] Register vehicles and add violation types.
- [ ] Create zone-specific fine rule and issue challan.
- [ ] Upload a JPG/PNG/WEBP evidence image under 5 MB.
- [ ] Download PDF and QR; verify reference using `/api/verify/{reference}`.
- [ ] Record exact cash/manual transaction; incorrect amount must be rejected.
- [ ] Submit and resolve a dispute.
- [ ] Verify dashboard, CSV report, notifications and audit logs.
- [ ] Create staff account; verify admin-only routes reject officer/cashier.
- [ ] Test with two organizations; ensure neither can access the other's records.
- [ ] Test mobile viewport and Render/Supabase deployment.
