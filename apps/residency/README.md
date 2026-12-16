# Residency Module — DormDeskk

## Functionality

- Housing application management
- Application approval, rejection and cancellation
- Bed assignment and student move-out
- Application status history
- Student room information

## Technologies

- Django and Django REST Framework
- JWT authentication and custom permissions
- Redis rate limiting and occupancy cache integration
- Celery delayed and periodic tasks
- ORM query optimization
- Nested serializers and annotated fields
- Custom filtering and pagination
- English, Russian and Kazakh localization

## API Endpoints

Base URL: /residency/api/

| Method | Endpoint |
|---|---|
| GET, POST | applications/ |
| GET, PATCH | applications/{id}/ |
| POST | applications/{id}/approve/ |
| POST | applications/{id}/reject/ |
| POST | applications/{id}/cancel/ |
| POST | applications/{id}/assign-bed/ |
| GET | residencies/ |
| GET | residencies/{id}/ |
| POST | residencies/{id}/move-out/ |
| GET | residencies/my-room/ |
| GET | my-room/ |
| GET | status-logs/ |
| GET | status-logs/{id}/ |

## Filtering

- Applications: status, preferred_building, preferred_room_type, student
- Residencies: status, student, bed, building
- Status logs: application, old_status, new_status

## Pagination

Default page size: 10.
Maximum page size: 50.

## Database Seeding

python manage.py seed_residency

## Testing

python manage.py test apps.residency

## Database Diagram

See ER_DIAGRAM.md.
