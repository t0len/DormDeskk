# Residency ER Diagram

```mermaid
erDiagram
    USER ||--o{ HOUSING_APPLICATION : submits
    USER o|--o{ HOUSING_APPLICATION : reviews
    BUILDING ||--o{ HOUSING_APPLICATION : receives
    HOUSING_APPLICATION o|--o| RESIDENCY : creates
    HOUSING_APPLICATION ||--o{ APPLICATION_STATUS_LOG : tracks
    USER ||--o{ APPLICATION_STATUS_LOG : changes
    USER ||--o{ RESIDENCY : occupies
    BUILDING ||--o{ FLOOR : contains
    FLOOR ||--o{ ROOM : contains
    ROOM ||--o{ BED : contains
    BED ||--o{ RESIDENCY : assigned_to

    HOUSING_APPLICATION {
        int id PK
        int student_id FK
        int preferred_building_id FK
        string preferred_room_type
        string status
        int reviewed_by_id FK
        datetime reviewed_at
        text rejection_reason
        text comment
    }

    RESIDENCY {
        int id PK
        int student_id FK
        int bed_id FK
        int application_id FK
        date start_date
        date planned_end_date
        date actual_end_date
        string status
    }

    APPLICATION_STATUS_LOG {
        int id PK
        int application_id FK
        int changed_by_id FK
        string old_status
        string new_status
        datetime created_at
    }
```
