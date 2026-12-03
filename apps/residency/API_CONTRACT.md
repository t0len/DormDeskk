# Residency REST API Contract

## Overview

The Residency module manages housing applications, student
residencies, bed assignments, and application status history.

Proposed base URL: /api/v1/residency/

All endpoints require authentication.
Existing Django HTML views must remain functional.

## 1. HousingApplication Endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | /applications/ | Student, Commandant |
| POST | /applications/ | Student |
| GET | /applications/{id}/ | Student, Commandant |
| PATCH | /applications/{id}/ | Student |
| POST | /applications/{id}/cancel/ | Student |
| POST | /applications/{id}/approve/ | Commandant |
| POST | /applications/{id}/reject/ | Commandant |
| POST | /applications/{id}/assign-bed/ | Commandant |

### Application Creation

Required fields:

- preferred_building
- preferred_room_type

Optional fields:

- comment

The student is assigned from the authenticated user.
The initial status is pending.

### Application Update

Students may update only the comment of their own
pending applications.

Students cannot modify the status, reviewer,
student identity, or review date directly.

### Application Status Transitions

- pending -> approved
- pending -> rejected
- pending -> cancelled

Rejected applications require a rejection reason.
Every status transition must create a status log.

Approval does not automatically create a residency.
Bed assignment is performed as a separate operation.

Physical deletion of applications is not supported.

## 2. Residency Endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | /residencies/ | Student, Commandant |
| GET | /residencies/{id}/ | Student, Commandant |
| POST | /residencies/{id}/move-out/ | Commandant |
| GET | /my-room/ | Student |

### Bed Assignment

Endpoint:

POST /applications/{id}/assign-bed/

Required fields:

- bed
- start_date
- planned_end_date

Business rules:

- The application must be approved.
- The student must not have another active residency.
- The bed must be in normal condition.
- The room type must match the application.
- The bed must belong to the requested building.
- The commandant must manage the relevant building.
- Residency dates must not overlap.
- The planned end date must be after the start date.
- Room gender restrictions must be respected.

Gender validation requires coordination with the Users
module because the current student model has no gender field.

### Move-out

Required field:

- actual_end_date

The residency status changes from active to ended.
Historical residency records must be preserved.
Physical deletion is not supported.

## 3. ApplicationStatusLog Endpoints

| Method | Endpoint | Access |
|---|---|---|
| GET | /status-logs/ | Student, Commandant |
| GET | /status-logs/{id}/ | Student, Commandant |

Status logs are read-only through the REST API.

Log records are created automatically by the application
status transition service.

POST, PUT, PATCH and DELETE requests are not supported.

## 4. Custom Permissions

Planned permission classes:

- IsApplicationOwner
- IsBuildingCommandantOfApplication
- IsResidencyOwner
- IsBuildingCommandantOfResidency
- CanViewApplicationStatusLog

Custom permissions must implement request-level
and object-level access checks.

Students can access only their own records.

Commandants can access only records belonging
to their managed buildings.

Security users have no access to Residency endpoints
unless explicitly required by future business rules.

List endpoints must use restricted querysets.

## 5. HTTP Response Codes

| Code | Description |
|---|---|
| 200 | Successful request |
| 201 | Resource created |
| 400 | Invalid input or business rule violation |
| 401 | Authentication required |
| 403 | Permission denied |
| 404 | Resource not found or outside accessible scope |
| 405 | HTTP method not allowed |
| 429 | Rate limit exceeded |

Authentication errors follow the shared project configuration.

## 6. Celery Integration

On-demand tasks:

- notify_application_decision
- notify_student_move_out

Periodic task:

- flag_overdue_residencies

The periodic task identifies overdue active residencies
and notifies the responsible commandants.

Automatic eviction is not supported.

## 7. Redis Integration

Application submission must use the shared Redis-based
rate limiting decorator.

Proposed rate limit:

- Scope: user
- Limit: 5 requests
- Period: minute

Housing occupancy cache invalidation must follow
the shared project cache contract.

## 8. Localization

Supported languages:

- English (en) - default
- Russian (ru)
- Kazakh (kk)

Model labels, validation errors, status descriptions,
API messages, and notification texts must be translated.

Language selection uses the shared user preference
and language middleware.

## 9. Cross-Module Compatibility

The following existing service functions must remain available:

- bed_is_occupied(bed, on_date)
- active_residency_for(user)

These functions are used by the Housing, Tickets,
and Passes modules.

Existing model names and relationships must remain compatible.

## 10. Integration Notes

The final URL prefix, authentication configuration,
pagination, and error response format must follow
the shared project API conventions.

This document defines the proposed API contract.
Endpoint implementation is planned for Sprints 2 and 3.
