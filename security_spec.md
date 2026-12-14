# Firestore Security Specification (`security_spec.md`)

## 1. Data Invariants
1. Every generated timetable snapshot stored at `/users/{userId}/timetables/{snapshotId}` belongs strictly to `{userId}`, and `ownerId` must equal `request.auth.uid` on creation and remain immutable on update.
2. All `id`, `userId`, `snapshotId`, and `ownerId` values must be 1–128 characters matching `^[a-zA-Z0-9_\-]+$`.
3. `createdAt` must equal `request.time` on creation and remain immutable; `updatedAt` must equal `request.time` on both creation and update.
4. `status` must be one of `['FEASIBLE', 'INFEASIBLE', 'TIMEOUT', 'CANCELLED']`.
5. No client may write to `/admins/{userId}` (admin markers are console/server-provisioned only); bootstrapped admin access requires both `request.auth.token.email == 'borseashwini81@gmail.com'` and `request.auth.token.email_verified == true`.
6. No unauthenticated or cross-user reads or writes are permitted on `/users/{userId}/timetables/{snapshotId}`.

## 2. Dirty Dozen Adversarial Payloads
1. Unauthenticated read or write to `/users/u1/timetables/snap_1` -> `PERMISSION_DENIED`.
2. Cross-user read or list of `/users/victim_uid/timetables` by `attacker_uid` -> `PERMISSION_DENIED`.
3. Cross-user create in `/users/u1/timetables/snap_1` with `ownerId: "u2"` -> `PERMISSION_DENIED`.
4. Shadow field injection on create (`extraAdminFlag: true`) -> `PERMISSION_DENIED` (`keys().hasOnly(...)`).
5. Oversized ID poisoning (`snapshotId` > 128 chars or containing `/..`) -> `PERMISSION_DENIED` (`isValidId`).
6. Oversized title (> 120 chars) or empty title -> `PERMISSION_DENIED`.
7. Invalid status value (`status: "HACKED"`) -> `PERMISSION_DENIED`.
8. Client-forged `createdAt` or `updatedAt` timestamp (`!= request.time`) -> `PERMISSION_DENIED`.
9. Update attempting to mutate immutable fields (`ownerId`, `id`, `createdAt`, `problem`, `result`) -> `PERMISSION_DENIED`.
10. Unverified email spoofing bootstrapped admin (`email: 'borseashwini81@gmail.com'`, `email_verified: false`) -> `PERMISSION_DENIED`.
11. Self-escalation write to `/admins/{uid}` by regular user -> `PERMISSION_DENIED`.
12. Unverified regular user (`email_verified: false`) attempting create/update -> `PERMISSION_DENIED`.
