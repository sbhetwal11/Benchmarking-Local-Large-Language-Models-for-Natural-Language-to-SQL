# Database Schema

## Server
- Instance: `localhost\SQLEXPRESS`
- Database: `PharmaBatchDB`

## Modules & Access Control

| Module | Tables | LocalAI | ChatGPT | Groq |
|--------|--------|---------|---------|------|
| Batch  | PharmaBatches, BatchProcessSteps | Full | No | No |
| MES    | MESProductionOrders, MESEquipmentLogs, MESDowntimeEvents | Full | No | No |
| CIP    | CIPCycles, CIPStepDetails | Full | Full | Full |

---

## Table: PharmaBatches (~2,000 rows)

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| BatchID | int | NOT NULL | IDENTITY PK |
| BatchNumber | nvarchar(20) | NOT NULL | UNIQUE |
| ProductName | nvarchar(150) | NOT NULL | |
| GenericName | nvarchar(150) | NOT NULL | |
| DrugClass | nvarchar(100) | NOT NULL | |
| Manufacturer | nvarchar(150) | NOT NULL | |
| ManufacturerCountry | nvarchar(60) | NOT NULL | |
| LotNumber | nvarchar(30) | NOT NULL | |
| NDCCode | nvarchar(20) | NOT NULL | |
| DosageForm | nvarchar(60) | NOT NULL | |
| Strength | nvarchar(50) | NOT NULL | |
| RouteOfAdmin | nvarchar(50) | NOT NULL | |
| QuantityProduced | int | NOT NULL | |
| QuantityReleased | int | NOT NULL | |
| UnitOfMeasure | nvarchar(20) | NOT NULL | Default 'units' |
| ManufactureDate | date | NOT NULL | |
| ExpiryDate | date | NOT NULL | |
| ReleaseDate | date | NULL | |
| BatchStatus | nvarchar(30) | NOT NULL | Default 'Pending' |
| QCStatus | nvarchar(30) | NOT NULL | Default 'Pending' |
| StorageCondition | nvarchar(100) | NOT NULL | |
| StorageTemp | nvarchar(30) | NOT NULL | |
| PackagingType | nvarchar(80) | NOT NULL | |
| GMPCertified | bit | NOT NULL | Default 1 |
| FDAApprovalNumber | nvarchar(30) | NULL | |
| RecallFlag | bit | NOT NULL | Default 0 |
| RecallReason | nvarchar(300) | NULL | |
| InspectorID | nvarchar(20) | NOT NULL | |
| Notes | nvarchar(500) | NULL | |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |
| UpdatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**Enum values:** BatchStatus: Released, QC Hold, Recalled, Pending | QCStatus: Passed, Failed, Pending | DosageForm: Film-Coated Tablet, Hard Gelatin Capsule, Delayed-Release Capsule, Tablet, Extended-Release Tablet, Metered Dose Inhaler, Solution for Injection | RouteOfAdmin: Oral, Subcutaneous, Inhalation

---

## Table: BatchProcessSteps (~14,500 rows)

Each row is one process step within a batch (6-8 steps per batch).

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| StepID | int | NOT NULL | IDENTITY PK |
| BatchID | int | NOT NULL | FK to PharmaBatches |
| BatchNumber | nvarchar(20) | NOT NULL | |
| StepSequence | int | NOT NULL | 1-8 |
| StepName | nvarchar(100) | NOT NULL | |
| EquipmentID | nvarchar(30) | NOT NULL | |
| EquipmentName | nvarchar(100) | NOT NULL | |
| OperatorID | nvarchar(20) | NOT NULL | |
| StartTime | datetime2 | NOT NULL | |
| EndTime | datetime2 | NOT NULL | |
| DurationMinutes | int | NOT NULL | |
| Temperature | decimal(5,1) | NULL | Celsius |
| Humidity | decimal(4,1) | NULL | Percentage |
| Pressure | decimal(6,2) | NULL | PSI |
| YieldPercent | decimal(5,2) | NULL | |
| Status | nvarchar(20) | NOT NULL | Default 'Completed' |
| Deviation | bit | NOT NULL | Default 0 |
| DeviationNote | nvarchar(300) | NULL | |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**StepName values:** Dispensing, Blending, Granulation, Drying, Compression, Coating, Packaging, QC Testing
**Status values:** Completed, Failed

---

## Table: MESProductionOrders (~3,000 rows)

Manufacturing execution system work orders.

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| OrderID | int | NOT NULL | IDENTITY PK |
| WorkOrderNumber | nvarchar(20) | NOT NULL | UNIQUE |
| ProductName | nvarchar(150) | NOT NULL | |
| ProductCode | nvarchar(30) | NOT NULL | |
| BatchSize | int | NOT NULL | |
| UnitOfMeasure | nvarchar(20) | NOT NULL | Default 'units' |
| PlannedStartDate | datetime2 | NOT NULL | |
| ActualStartDate | datetime2 | NULL | |
| PlannedEndDate | datetime2 | NOT NULL | |
| ActualEndDate | datetime2 | NULL | |
| ProductionLine | nvarchar(50) | NOT NULL | |
| Area | nvarchar(50) | NOT NULL | |
| Priority | nvarchar(20) | NOT NULL | Default 'Medium' |
| Status | nvarchar(30) | NOT NULL | Default 'Scheduled' |
| OEE_Availability | decimal(5,2) | NULL | Percentage |
| OEE_Performance | decimal(5,2) | NULL | Percentage |
| OEE_Quality | decimal(5,2) | NULL | Percentage |
| OEE_Overall | decimal(5,2) | NULL | Percentage |
| PlannedQuantity | int | NOT NULL | |
| ActualQuantity | int | NULL | |
| RejectQuantity | int | NULL | Default 0 |
| ScheduledBy | nvarchar(50) | NOT NULL | |
| Notes | nvarchar(500) | NULL | |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |
| UpdatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**Status values:** Scheduled, In Progress, Completed, On Hold, Cancelled
**Priority values:** High, Medium, Low
**ProductionLine values:** Line-A, Line-B, Line-C, Line-D, Line-E
**Area values:** Solid Dosage, Liquid Dosage

---

## Table: MESEquipmentLogs (~15,000 rows)

Equipment state tracking over time.

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| LogID | int | NOT NULL | IDENTITY PK |
| EquipmentID | nvarchar(30) | NOT NULL | |
| EquipmentName | nvarchar(100) | NOT NULL | |
| EquipmentType | nvarchar(50) | NOT NULL | |
| ProductionLine | nvarchar(50) | NOT NULL | |
| State | nvarchar(30) | NOT NULL | |
| StartTime | datetime2 | NOT NULL | |
| EndTime | datetime2 | NOT NULL | |
| DurationMinutes | int | NOT NULL | |
| OperatorID | nvarchar(20) | NULL | |
| WorkOrderNumber | nvarchar(20) | NULL | |
| Notes | nvarchar(300) | NULL | |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**State values:** Running, Idle, Maintenance, Changeover, Cleaning, Breakdown
**EquipmentType values:** Mixer, Granulator, Tablet Press, Coating Pan, Dryer, Filler, Packager, Inspection

---

## Table: MESDowntimeEvents (~5,000 rows)

Equipment downtime tracking and root cause analysis.

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| EventID | int | NOT NULL | IDENTITY PK |
| EquipmentID | nvarchar(30) | NOT NULL | |
| EquipmentName | nvarchar(100) | NOT NULL | |
| ProductionLine | nvarchar(50) | NOT NULL | |
| StartTime | datetime2 | NOT NULL | |
| EndTime | datetime2 | NOT NULL | |
| DurationMinutes | int | NOT NULL | |
| Category | nvarchar(30) | NOT NULL | Planned or Unplanned |
| Reason | nvarchar(200) | NOT NULL | |
| ReasonCategory | nvarchar(50) | NOT NULL | |
| Impact | nvarchar(30) | NOT NULL | Default 'Minor' |
| RootCause | nvarchar(300) | NULL | |
| CorrectiveAction | nvarchar(300) | NULL | |
| ReportedBy | nvarchar(50) | NOT NULL | |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**Category values:** Planned, Unplanned
**ReasonCategory values:** Mechanical, Electrical, Material, Changeover, Scheduled Maintenance, Process, Operator
**Impact values:** Critical, Major, Minor

---

## Table: CIPCycles (~4,000 rows)

Clean-In-Place cleaning cycles for equipment.

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| CycleID | int | NOT NULL | IDENTITY PK |
| CycleNumber | nvarchar(20) | NOT NULL | UNIQUE |
| EquipmentID | nvarchar(30) | NOT NULL | |
| EquipmentName | nvarchar(100) | NOT NULL | |
| EquipmentType | nvarchar(50) | NOT NULL | |
| RecipeName | nvarchar(100) | NOT NULL | |
| StartTime | datetime2 | NOT NULL | |
| EndTime | datetime2 | NOT NULL | |
| TotalDurationMinutes | int | NOT NULL | |
| Result | nvarchar(20) | NOT NULL | Default 'Pass' |
| FinalConductivity | decimal(6,2) | NULL | uS/cm |
| FinalTOC | decimal(6,2) | NULL | ppb |
| FinalpH | decimal(4,2) | NULL | |
| ConductivityLimit | decimal(6,2) | NOT NULL | Default 1.30 |
| TOCLimit | decimal(6,2) | NOT NULL | Default 50.00 |
| OperatorID | nvarchar(20) | NOT NULL | |
| VerifiedBy | nvarchar(50) | NULL | |
| ProductBefore | nvarchar(150) | NULL | |
| ProductAfter | nvarchar(150) | NULL | |
| Notes | nvarchar(500) | NULL | |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**Result values:** Pass, Fail
**RecipeName values:** Standard CIP, Allergen CIP, Heavy Soil CIP, Sanitize Only, API Changeover CIP
**EquipmentType values:** Vessel, Tank, Reactor, Pipe, Filler, Heat Exchanger

---

## Table: CIPStepDetails (~20,000 rows)

Individual steps within each CIP cycle.

| Column | Data Type | Nullable | Notes |
|--------|-----------|----------|-------|
| StepID | int | NOT NULL | IDENTITY PK |
| CycleID | int | NOT NULL | FK to CIPCycles |
| CycleNumber | nvarchar(20) | NOT NULL | |
| StepSequence | int | NOT NULL | |
| StepName | nvarchar(50) | NOT NULL | |
| ChemicalUsed | nvarchar(100) | NOT NULL | |
| ChemicalConcentration | decimal(5,2) | NULL | Percentage |
| SetpointTemp | decimal(5,1) | NOT NULL | Celsius |
| ActualTemp | decimal(5,1) | NOT NULL | Celsius |
| FlowRate | decimal(6,1) | NOT NULL | L/min |
| SetpointFlowRate | decimal(6,1) | NOT NULL | L/min |
| DurationSeconds | int | NOT NULL | |
| SetpointDuration | int | NOT NULL | |
| Conductivity | decimal(6,2) | NULL | uS/cm |
| Status | nvarchar(20) | NOT NULL | Default 'Completed' |
| Recirculations | int | NULL | Default 1 |
| CreatedAt | datetime2 | NOT NULL | Default sysutcdatetime() |

**StepName values:** Pre-Rinse, Caustic Wash, Intermediate Rinse, Acid Wash, Final Rinse, Sanitize
**Status values:** Completed, Failed
