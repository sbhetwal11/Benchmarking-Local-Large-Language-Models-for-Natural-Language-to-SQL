"""
Phase 2 Database Setup — Creates tables and populates with realistic synthetic data.

Tables created:
  - BatchProcessSteps   (~12,000 rows)  — linked to existing PharmaBatches
  - MESProductionOrders  (~3,000 rows)
  - MESEquipmentLogs     (~15,000 rows)
  - MESDowntimeEvents    (~5,000 rows)
  - CIPCycles            (~4,000 rows)
  - CIPStepDetails       (~20,000 rows)

Run:  python setup_phase2.py
"""

import os
import sys
import random
import pyodbc
from datetime import datetime, timedelta
from decimal import Decimal
from dotenv import load_dotenv

load_dotenv()

# ── Connection ──────────────────────────────────────────────────────────

def get_admin_conn():
    """Connect with Windows auth (admin) to create tables and grant perms."""
    server = os.getenv('DB_SERVER', r'localhost\SQLEXPRESS')
    db = os.getenv('DB_NAME', 'PharmaBatchDB')
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={server};"
        f"DATABASE={db};"
        f"Trusted_Connection=yes;",
        autocommit=True,
    )


# ── Realistic data pools ───────────────────────────────────────────────

PRODUCTS = [
    ("Lisinopril", "Lisinopril", "ACE Inhibitor", "Tablet", "10mg", "Oral"),
    ("Lisinopril", "Lisinopril", "ACE Inhibitor", "Tablet", "20mg", "Oral"),
    ("Metformin HCl", "Metformin", "Biguanide", "Film-Coated Tablet", "500mg", "Oral"),
    ("Metformin HCl", "Metformin", "Biguanide", "Film-Coated Tablet", "1000mg", "Oral"),
    ("Atorvastatin Calcium", "Atorvastatin", "Statin", "Film-Coated Tablet", "20mg", "Oral"),
    ("Atorvastatin Calcium", "Atorvastatin", "Statin", "Film-Coated Tablet", "40mg", "Oral"),
    ("Amlodipine Besylate", "Amlodipine", "Calcium Channel Blocker", "Tablet", "5mg", "Oral"),
    ("Omeprazole", "Omeprazole", "Proton Pump Inhibitor", "Delayed-Release Capsule", "20mg", "Oral"),
    ("Omeprazole", "Omeprazole", "Proton Pump Inhibitor", "Delayed-Release Capsule", "40mg", "Oral"),
    ("Losartan Potassium", "Losartan", "ARB", "Film-Coated Tablet", "50mg", "Oral"),
    ("Losartan Potassium", "Losartan", "ARB", "Film-Coated Tablet", "100mg", "Oral"),
    ("Levothyroxine Sodium", "Levothyroxine", "Thyroid Hormone", "Tablet", "50mcg", "Oral"),
    ("Levothyroxine Sodium", "Levothyroxine", "Thyroid Hormone", "Tablet", "100mcg", "Oral"),
    ("Gabapentin", "Gabapentin", "Anticonvulsant", "Hard Gelatin Capsule", "300mg", "Oral"),
    ("Gabapentin", "Gabapentin", "Anticonvulsant", "Hard Gelatin Capsule", "400mg", "Oral"),
    ("Sertraline HCl", "Sertraline", "SSRI", "Film-Coated Tablet", "50mg", "Oral"),
    ("Sertraline HCl", "Sertraline", "SSRI", "Film-Coated Tablet", "100mg", "Oral"),
    ("Montelukast Sodium", "Montelukast", "Leukotriene Antagonist", "Film-Coated Tablet", "10mg", "Oral"),
    ("Pantoprazole Sodium", "Pantoprazole", "Proton Pump Inhibitor", "Delayed-Release Capsule", "40mg", "Oral"),
    ("Escitalopram Oxalate", "Escitalopram", "SSRI", "Film-Coated Tablet", "10mg", "Oral"),
    ("Albuterol Sulfate", "Albuterol", "Beta-2 Agonist", "Metered Dose Inhaler", "90mcg/actuation", "Inhalation"),
    ("Insulin Glargine", "Insulin Glargine", "Insulin Analog", "Solution for Injection", "100 units/mL", "Subcutaneous"),
    ("Rosuvastatin Calcium", "Rosuvastatin", "Statin", "Film-Coated Tablet", "10mg", "Oral"),
    ("Clopidogrel Bisulfate", "Clopidogrel", "Antiplatelet", "Film-Coated Tablet", "75mg", "Oral"),
    ("Tamsulosin HCl", "Tamsulosin", "Alpha Blocker", "Extended-Release Tablet", "0.4mg", "Oral"),
]

MANUFACTURERS = [
    ("Cipla Ltd", "India"),
    ("Teva Pharmaceutical", "Israel"),
    ("Sun Pharma", "India"),
    ("Mylan N.V.", "Netherlands"),
    ("Dr. Reddy's Laboratories", "India"),
    ("Aurobindo Pharma", "India"),
    ("Lupin Limited", "India"),
    ("Sandoz (Novartis)", "Switzerland"),
    ("Hikma Pharmaceuticals", "Jordan"),
    ("Amneal Pharmaceuticals", "USA"),
    ("Zydus Lifesciences", "India"),
    ("Glenmark Pharmaceuticals", "India"),
]

BATCH_STATUSES = ["Released", "Released", "Released", "Released", "QC Hold", "Recalled", "Pending"]
QC_STATUSES_MAP = {
    "Released": ["Passed", "Passed", "Passed", "Passed"],
    "QC Hold": ["Pending", "Failed"],
    "Recalled": ["Passed", "Failed"],
    "Pending": ["Pending"],
}

STORAGE_CONDITIONS = [
    ("Room Temperature", "15-25°C", "Blister Pack"),
    ("Room Temperature", "15-25°C", "HDPE Bottle"),
    ("Room Temperature", "15-25°C", "Aluminum Foil Strip"),
    ("Refrigerated", "2-8°C", "Pre-filled Syringe"),
    ("Refrigerated", "2-8°C", "Glass Vial"),
    ("Room Temperature", "15-30°C", "Canister"),
]

PROCESS_STEPS = [
    "Dispensing", "Blending", "Granulation", "Drying",
    "Compression", "Coating", "Packaging", "QC Testing",
]

EQUIPMENT_MAP = {
    "Dispensing": [("DSP-001", "Mettler Toledo XPR"), ("DSP-002", "Sartorius Cubis II")],
    "Blending": [("BLD-001", "GEA PharmaConnect Blender"), ("BLD-002", "Patterson-Kelley V-Blender")],
    "Granulation": [("GRN-001", "GEA Pharma FlexStream"), ("GRN-002", "Glatt GPCG Granulator")],
    "Drying": [("DRY-001", "GEA Aeromatic Dryer"), ("DRY-002", "Glatt WSG Fluid Bed")],
    "Compression": [("CMP-001", "Fette P3010 Press"), ("CMP-002", "Korsch XL 400"), ("CMP-003", "IMA Prexima 300")],
    "Coating": [("COT-001", "O'Hara Labcoat II"), ("COT-002", "GEA Solidlab Coater")],
    "Packaging": [("PKG-001", "Uhlmann UPS 4"), ("PKG-002", "Marchesini MA 355"), ("PKG-003", "IMA C2070")],
    "QC Testing": [("QCL-001", "Agilent HPLC 1260"), ("QCL-002", "Shimadzu UV-2600i")],
}

INSPECTORS = [f"INS-{i:03d}" for i in range(1, 21)]
OPERATORS = [f"OP-{i:03d}" for i in range(1, 31)]

# MES data pools
PRODUCTION_LINES = ["Line-A", "Line-B", "Line-C", "Line-D", "Line-E"]
AREAS = ["Solid Dosage", "Liquid Dosage", "Packaging", "Sterile Manufacturing"]
MES_EQUIPMENT = [
    ("MXR-001", "High-Shear Mixer", "Mixer"),
    ("MXR-002", "Planetary Mixer", "Mixer"),
    ("GRN-001", "Fluid Bed Granulator", "Granulator"),
    ("GRN-002", "Wet Granulator", "Granulator"),
    ("TBP-001", "Rotary Tablet Press A", "Tablet Press"),
    ("TBP-002", "Rotary Tablet Press B", "Tablet Press"),
    ("TBP-003", "Single-Punch Press", "Tablet Press"),
    ("COT-001", "Coating Pan A", "Coating Pan"),
    ("COT-002", "Coating Pan B", "Coating Pan"),
    ("FBD-001", "Fluid Bed Dryer A", "Dryer"),
    ("FBD-002", "Fluid Bed Dryer B", "Dryer"),
    ("FIL-001", "Capsule Filler A", "Filler"),
    ("FIL-002", "Capsule Filler B", "Filler"),
    ("PKG-001", "Blister Pack Line 1", "Packager"),
    ("PKG-002", "Blister Pack Line 2", "Packager"),
    ("PKG-003", "Bottle Line 1", "Packager"),
    ("INS-001", "Vision Inspection A", "Inspection"),
    ("INS-002", "Vision Inspection B", "Inspection"),
]

EQUIP_STATES = ["Running", "Idle", "Maintenance", "Changeover", "Cleaning", "Breakdown"]
EQUIP_STATE_WEIGHTS = [40, 20, 8, 12, 12, 8]

DOWNTIME_REASONS = {
    "Mechanical": [
        "Bearing failure", "Belt wear", "Seal leak", "Punch breakage",
        "Roller jam", "Valve malfunction", "Motor overheating",
    ],
    "Electrical": [
        "Sensor fault", "PLC communication error", "Power supply failure",
        "Drive fault", "Wiring short", "Control panel fault",
    ],
    "Material": [
        "Material shortage", "Wrong material delivered", "Bulk density issue",
        "Moisture content out of spec", "Particle size deviation",
    ],
    "Changeover": [
        "Product changeover", "Batch changeover", "Format change",
        "Die set change", "Tooling change",
    ],
    "Scheduled Maintenance": [
        "Preventive maintenance", "Calibration", "Lubrication",
        "Filter replacement", "Annual qualification",
    ],
    "Process": [
        "Yield deviation", "Weight variation", "Hardness out of spec",
        "Dissolution failure", "Content uniformity issue",
    ],
    "Operator": [
        "Training", "Shift handover delay", "Documentation error",
        "Setup error", "Incorrect parameter entry",
    ],
}

# CIP data pools
CIP_EQUIPMENT = [
    ("VES-001", "Mixing Vessel A", "Vessel"),
    ("VES-002", "Mixing Vessel B", "Vessel"),
    ("VES-003", "Mixing Vessel C", "Vessel"),
    ("TNK-001", "Holding Tank 1", "Tank"),
    ("TNK-002", "Holding Tank 2", "Tank"),
    ("TNK-003", "Buffer Tank", "Tank"),
    ("RCT-001", "Reactor A", "Reactor"),
    ("RCT-002", "Reactor B", "Reactor"),
    ("PIP-001", "Transfer Line A", "Pipe"),
    ("PIP-002", "Transfer Line B", "Pipe"),
    ("PIP-003", "Distribution Manifold", "Pipe"),
    ("FIL-001", "Filler Line A", "Filler"),
    ("FIL-002", "Filler Line B", "Filler"),
    ("HEX-001", "Heat Exchanger A", "Heat Exchanger"),
    ("HEX-002", "Heat Exchanger B", "Heat Exchanger"),
]

CIP_RECIPES = ["Standard CIP", "Allergen CIP", "Heavy Soil CIP", "Sanitize Only", "API Changeover CIP"]

CIP_STEPS = [
    ("Pre-Rinse", "Purified Water", 0.0, 25.0, 120.0, 180),
    ("Caustic Wash", "NaOH 1.0%", 1.0, 75.0, 100.0, 600),
    ("Intermediate Rinse", "Purified Water", 0.0, 25.0, 120.0, 180),
    ("Acid Wash", "Phosphoric Acid 0.5%", 0.5, 55.0, 100.0, 300),
    ("Final Rinse", "WFI", 0.0, 25.0, 130.0, 240),
    ("Sanitize", "Hot WFI", 0.0, 80.0, 80.0, 300),
]

CIP_PRODUCTS = [
    "Lisinopril 10mg", "Metformin 500mg", "Atorvastatin 20mg",
    "Amlodipine 5mg", "Omeprazole 20mg", "Losartan 50mg",
    "Sertraline 50mg", "Gabapentin 300mg", "Pantoprazole 40mg",
    "Rosuvastatin 10mg", "Clopidogrel 75mg", "Levothyroxine 50mcg",
]


# ── Helper functions ───────────────────────────────────────────────────

def rand_date(start, end):
    """Random datetime between start and end."""
    delta = end - start
    secs = random.randint(0, int(delta.total_seconds()))
    return start + timedelta(seconds=secs)


def rand_ndc():
    return f"{random.randint(10000,99999)}-{random.randint(100,999)}-{random.randint(10,99)}"


def batch_num(prefix, n):
    return f"{prefix}-{n:06d}"


# ── DDL ─────────────────────────────────────────────────────────────────

DDL_STATEMENTS = [
    # BatchProcessSteps
    """
    IF OBJECT_ID('dbo.BatchProcessSteps', 'U') IS NOT NULL DROP TABLE dbo.BatchProcessSteps;
    CREATE TABLE dbo.BatchProcessSteps (
        StepID              INT IDENTITY(1,1) PRIMARY KEY,
        BatchID             INT NOT NULL,
        BatchNumber         NVARCHAR(20) NOT NULL,
        StepSequence        INT NOT NULL,
        StepName            NVARCHAR(100) NOT NULL,
        EquipmentID         NVARCHAR(30) NOT NULL,
        EquipmentName       NVARCHAR(100) NOT NULL,
        OperatorID          NVARCHAR(20) NOT NULL,
        StartTime           DATETIME2 NOT NULL,
        EndTime             DATETIME2 NOT NULL,
        DurationMinutes     INT NOT NULL,
        Temperature         DECIMAL(5,1),
        Humidity            DECIMAL(4,1),
        Pressure            DECIMAL(6,2),
        YieldPercent        DECIMAL(5,2),
        Status              NVARCHAR(20) NOT NULL DEFAULT 'Completed',
        Deviation           BIT NOT NULL DEFAULT 0,
        DeviationNote       NVARCHAR(300),
        CreatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
    """,

    # MESProductionOrders
    """
    IF OBJECT_ID('dbo.MESProductionOrders', 'U') IS NOT NULL DROP TABLE dbo.MESProductionOrders;
    CREATE TABLE dbo.MESProductionOrders (
        OrderID             INT IDENTITY(1,1) PRIMARY KEY,
        WorkOrderNumber     NVARCHAR(20) NOT NULL UNIQUE,
        ProductName         NVARCHAR(150) NOT NULL,
        ProductCode         NVARCHAR(30) NOT NULL,
        BatchSize           INT NOT NULL,
        UnitOfMeasure       NVARCHAR(20) NOT NULL DEFAULT 'units',
        PlannedStartDate    DATETIME2 NOT NULL,
        ActualStartDate     DATETIME2,
        PlannedEndDate      DATETIME2 NOT NULL,
        ActualEndDate       DATETIME2,
        ProductionLine      NVARCHAR(50) NOT NULL,
        Area                NVARCHAR(50) NOT NULL,
        Priority            NVARCHAR(20) NOT NULL DEFAULT 'Medium',
        Status              NVARCHAR(30) NOT NULL DEFAULT 'Scheduled',
        OEE_Availability    DECIMAL(5,2),
        OEE_Performance     DECIMAL(5,2),
        OEE_Quality         DECIMAL(5,2),
        OEE_Overall         DECIMAL(5,2),
        PlannedQuantity     INT NOT NULL,
        ActualQuantity      INT,
        RejectQuantity      INT DEFAULT 0,
        ScheduledBy         NVARCHAR(50) NOT NULL,
        Notes               NVARCHAR(500),
        CreatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
        UpdatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
    """,

    # MESEquipmentLogs
    """
    IF OBJECT_ID('dbo.MESEquipmentLogs', 'U') IS NOT NULL DROP TABLE dbo.MESEquipmentLogs;
    CREATE TABLE dbo.MESEquipmentLogs (
        LogID               INT IDENTITY(1,1) PRIMARY KEY,
        EquipmentID         NVARCHAR(30) NOT NULL,
        EquipmentName       NVARCHAR(100) NOT NULL,
        EquipmentType       NVARCHAR(50) NOT NULL,
        ProductionLine      NVARCHAR(50) NOT NULL,
        State               NVARCHAR(30) NOT NULL,
        StartTime           DATETIME2 NOT NULL,
        EndTime             DATETIME2 NOT NULL,
        DurationMinutes     INT NOT NULL,
        OperatorID          NVARCHAR(20),
        WorkOrderNumber     NVARCHAR(20),
        Notes               NVARCHAR(300),
        CreatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
    """,

    # MESDowntimeEvents
    """
    IF OBJECT_ID('dbo.MESDowntimeEvents', 'U') IS NOT NULL DROP TABLE dbo.MESDowntimeEvents;
    CREATE TABLE dbo.MESDowntimeEvents (
        EventID             INT IDENTITY(1,1) PRIMARY KEY,
        EquipmentID         NVARCHAR(30) NOT NULL,
        EquipmentName       NVARCHAR(100) NOT NULL,
        ProductionLine      NVARCHAR(50) NOT NULL,
        StartTime           DATETIME2 NOT NULL,
        EndTime             DATETIME2 NOT NULL,
        DurationMinutes     INT NOT NULL,
        Category            NVARCHAR(30) NOT NULL,
        Reason              NVARCHAR(200) NOT NULL,
        ReasonCategory      NVARCHAR(50) NOT NULL,
        Impact              NVARCHAR(30) NOT NULL DEFAULT 'Minor',
        RootCause           NVARCHAR(300),
        CorrectiveAction    NVARCHAR(300),
        ReportedBy          NVARCHAR(50) NOT NULL,
        CreatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
    """,

    # CIPCycles
    """
    IF OBJECT_ID('dbo.CIPStepDetails', 'U') IS NOT NULL DROP TABLE dbo.CIPStepDetails;
    IF OBJECT_ID('dbo.CIPCycles', 'U') IS NOT NULL DROP TABLE dbo.CIPCycles;
    CREATE TABLE dbo.CIPCycles (
        CycleID             INT IDENTITY(1,1) PRIMARY KEY,
        CycleNumber         NVARCHAR(20) NOT NULL UNIQUE,
        EquipmentID         NVARCHAR(30) NOT NULL,
        EquipmentName       NVARCHAR(100) NOT NULL,
        EquipmentType       NVARCHAR(50) NOT NULL,
        RecipeName          NVARCHAR(100) NOT NULL,
        StartTime           DATETIME2 NOT NULL,
        EndTime             DATETIME2 NOT NULL,
        TotalDurationMinutes INT NOT NULL,
        Result              NVARCHAR(20) NOT NULL DEFAULT 'Pass',
        FinalConductivity   DECIMAL(6,2),
        FinalTOC            DECIMAL(6,2),
        FinalpH             DECIMAL(4,2),
        ConductivityLimit   DECIMAL(6,2) NOT NULL DEFAULT 1.30,
        TOCLimit            DECIMAL(6,2) NOT NULL DEFAULT 50.00,
        OperatorID          NVARCHAR(20) NOT NULL,
        VerifiedBy          NVARCHAR(50),
        ProductBefore       NVARCHAR(150),
        ProductAfter        NVARCHAR(150),
        Notes               NVARCHAR(500),
        CreatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
    """,

    # CIPStepDetails
    """
    CREATE TABLE dbo.CIPStepDetails (
        StepID              INT IDENTITY(1,1) PRIMARY KEY,
        CycleID             INT NOT NULL REFERENCES dbo.CIPCycles(CycleID),
        CycleNumber         NVARCHAR(20) NOT NULL,
        StepSequence        INT NOT NULL,
        StepName            NVARCHAR(50) NOT NULL,
        ChemicalUsed        NVARCHAR(100) NOT NULL,
        ChemicalConcentration DECIMAL(5,2),
        SetpointTemp        DECIMAL(5,1) NOT NULL,
        ActualTemp          DECIMAL(5,1) NOT NULL,
        FlowRate            DECIMAL(6,1) NOT NULL,
        SetpointFlowRate    DECIMAL(6,1) NOT NULL,
        DurationSeconds     INT NOT NULL,
        SetpointDuration    INT NOT NULL,
        Conductivity        DECIMAL(6,2),
        Status              NVARCHAR(20) NOT NULL DEFAULT 'Completed',
        Recirculations      INT DEFAULT 1,
        CreatedAt           DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
    """,

    # Indexes
    """
    CREATE NONCLUSTERED INDEX IX_BatchProcessSteps_BatchID ON dbo.BatchProcessSteps(BatchID);
    CREATE NONCLUSTERED INDEX IX_BatchProcessSteps_StepName ON dbo.BatchProcessSteps(StepName);
    CREATE NONCLUSTERED INDEX IX_MESProductionOrders_Status ON dbo.MESProductionOrders(Status);
    CREATE NONCLUSTERED INDEX IX_MESProductionOrders_Line ON dbo.MESProductionOrders(ProductionLine);
    CREATE NONCLUSTERED INDEX IX_MESEquipmentLogs_EquipID ON dbo.MESEquipmentLogs(EquipmentID);
    CREATE NONCLUSTERED INDEX IX_MESEquipmentLogs_State ON dbo.MESEquipmentLogs(State);
    CREATE NONCLUSTERED INDEX IX_MESDowntimeEvents_Category ON dbo.MESDowntimeEvents(ReasonCategory);
    CREATE NONCLUSTERED INDEX IX_CIPCycles_Equipment ON dbo.CIPCycles(EquipmentID);
    CREATE NONCLUSTERED INDEX IX_CIPCycles_Result ON dbo.CIPCycles(Result);
    CREATE NONCLUSTERED INDEX IX_CIPStepDetails_CycleID ON dbo.CIPStepDetails(CycleID);
    """,
]


# ── Data generators ────────────────────────────────────────────────────

def generate_extra_batches(conn):
    """Add ~1800 more batches to PharmaBatches to bring total to ~2000."""
    print("  Generating additional PharmaBatches...")
    cursor = conn.cursor()

    # Check current count
    cursor.execute("SELECT COUNT(*) FROM dbo.PharmaBatches")
    existing = cursor.fetchone()[0]
    target = 2000
    to_add = max(0, target - existing)
    if to_add == 0:
        print(f"    Already have {existing} rows, skipping.")
        return

    start_date = datetime(2022, 1, 1)
    end_date = datetime(2025, 12, 31)

    rows = []
    for i in range(to_add):
        prod = random.choice(PRODUCTS)
        mfg = random.choice(MANUFACTURERS)
        mfg_date = rand_date(start_date, end_date)
        expiry = mfg_date + timedelta(days=random.randint(365, 1095))
        batch_status = random.choice(BATCH_STATUSES)
        qc_status = random.choice(QC_STATUSES_MAP[batch_status])
        release_date = mfg_date + timedelta(days=random.randint(7, 45)) if batch_status == "Released" else None
        storage = random.choice(STORAGE_CONDITIONS)
        # Match storage to dosage form
        if prod[3] in ("Solution for Injection",):
            storage = ("Refrigerated", "2-8°C", "Pre-filled Syringe")
        elif prod[3] == "Metered Dose Inhaler":
            storage = ("Room Temperature", "15-30°C", "Canister")

        qty_produced = random.randint(5000, 500000)
        qty_released = int(qty_produced * random.uniform(0.92, 1.0)) if batch_status == "Released" else 0
        recall = 1 if batch_status == "Recalled" else 0
        recall_reason = random.choice([
            "Contamination detected", "Potency below specification",
            "Stability failure", "Label error", "Foreign particle found",
        ]) if recall else None

        bn = f"PB-{existing + i + 1:06d}"

        rows.append((
            bn, prod[0], prod[1], prod[2], mfg[0], mfg[1],
            f"LOT-{random.randint(100000,999999)}", rand_ndc(),
            prod[3], prod[4], prod[5],
            qty_produced, qty_released, "units",
            mfg_date.date(), expiry.date(), release_date.date() if release_date else None,
            batch_status, qc_status,
            storage[0], storage[1], storage[2],
            1, f"FDA-{random.randint(100000,999999)}" if random.random() > 0.1 else None,
            recall, recall_reason,
            random.choice(INSPECTORS), None,
        ))

    cursor.executemany("""
        INSERT INTO dbo.PharmaBatches (
            BatchNumber, ProductName, GenericName, DrugClass, Manufacturer, ManufacturerCountry,
            LotNumber, NDCCode, DosageForm, Strength, RouteOfAdmin,
            QuantityProduced, QuantityReleased, UnitOfMeasure,
            ManufactureDate, ExpiryDate, ReleaseDate,
            BatchStatus, QCStatus,
            StorageCondition, StorageTemp, PackagingType,
            GMPCertified, FDAApprovalNumber, RecallFlag, RecallReason,
            InspectorID, Notes
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, rows)
    print(f"    Inserted {len(rows)} new batches (total ~{existing + len(rows)})")


def generate_batch_process_steps(conn):
    """Generate process steps for every batch."""
    print("  Generating BatchProcessSteps...")
    cursor = conn.cursor()

    cursor.execute("SELECT BatchID, BatchNumber, ManufactureDate, DosageForm FROM dbo.PharmaBatches")
    batches = cursor.fetchall()

    rows = []
    for batch_id, batch_num, mfg_date, dosage_form in batches:
        # Determine which steps apply based on dosage form
        if dosage_form in ("Metered Dose Inhaler", "Solution for Injection"):
            steps = ["Dispensing", "Blending", "QC Testing", "Packaging"]
        elif "Capsule" in (dosage_form or ""):
            steps = ["Dispensing", "Blending", "Granulation", "Drying", "Packaging", "QC Testing"]
        else:
            steps = list(PROCESS_STEPS)  # Full tablet process

        step_time = datetime.combine(mfg_date, datetime.min.time()) + timedelta(hours=6)

        for seq, step_name in enumerate(steps, 1):
            equip = random.choice(EQUIPMENT_MAP.get(step_name, [("GEN-001", "Generic Equipment")]))
            duration = random.randint(15, 240)
            end_time = step_time + timedelta(minutes=duration)

            # Realistic temperatures per step
            temp_ranges = {
                "Dispensing": (20, 25), "Blending": (22, 28), "Granulation": (40, 65),
                "Drying": (50, 80), "Compression": (22, 30), "Coating": (35, 55),
                "Packaging": (20, 25), "QC Testing": (20, 25),
            }
            t_low, t_high = temp_ranges.get(step_name, (20, 30))
            temp = round(random.uniform(t_low, t_high), 1)
            humidity = round(random.uniform(30, 55), 1)
            pressure = round(random.uniform(8, 45), 2)

            has_deviation = random.random() < 0.03
            yield_pct = round(random.uniform(85, 94), 2) if has_deviation else round(random.uniform(96, 100), 2)

            deviation_notes = [
                "Temperature excursion noted", "Humidity above limit",
                "Equipment vibration detected", "Yield below target",
                "Minor particle contamination", "Pressure fluctuation",
            ]

            rows.append((
                batch_id, batch_num, seq, step_name,
                equip[0], equip[1], random.choice(OPERATORS),
                step_time, end_time, duration,
                temp, humidity, pressure, yield_pct,
                "Failed" if (has_deviation and random.random() < 0.3) else "Completed",
                1 if has_deviation else 0,
                random.choice(deviation_notes) if has_deviation else None,
            ))

            step_time = end_time + timedelta(minutes=random.randint(10, 60))

    # Insert in batches of 1000
    for i in range(0, len(rows), 1000):
        cursor.executemany("""
            INSERT INTO dbo.BatchProcessSteps (
                BatchID, BatchNumber, StepSequence, StepName,
                EquipmentID, EquipmentName, OperatorID,
                StartTime, EndTime, DurationMinutes,
                Temperature, Humidity, Pressure, YieldPercent,
                Status, Deviation, DeviationNote
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, rows[i:i+1000])
    print(f"    Inserted {len(rows)} process step records")


def generate_mes_production_orders(conn):
    """Generate ~3000 MES production orders."""
    print("  Generating MESProductionOrders...")
    cursor = conn.cursor()

    start_date = datetime(2023, 1, 1)
    end_date = datetime(2025, 12, 31)
    schedulers = ["Sarah Chen", "Mike Rodriguez", "Priya Patel", "James Wilson", "Aisha Khan"]

    rows = []
    for i in range(3000):
        prod = random.choice(PRODUCTS)
        product_code = f"PC-{prod[1][:3].upper()}-{prod[4].replace(' ','').replace('/','')[:6]}"
        line = random.choice(PRODUCTION_LINES)
        area = random.choice(AREAS[:2])  # Solid or Liquid

        planned_start = rand_date(start_date, end_date)
        duration_hours = random.randint(4, 72)
        planned_end = planned_start + timedelta(hours=duration_hours)

        # 85% completed, 5% in progress, 5% on hold, 3% scheduled, 2% cancelled
        r = random.random()
        if r < 0.85:
            status = "Completed"
        elif r < 0.90:
            status = "In Progress"
        elif r < 0.95:
            status = "On Hold"
        elif r < 0.98:
            status = "Scheduled"
        else:
            status = "Cancelled"

        delay_hours = random.randint(-2, 8) if status in ("Completed", "In Progress") else 0
        actual_start = planned_start + timedelta(hours=delay_hours) if status != "Scheduled" else None
        actual_end = (actual_start + timedelta(hours=duration_hours + random.randint(-2, 6))
                     if status == "Completed" and actual_start else None)

        batch_size = random.choice([10000, 25000, 50000, 100000, 200000, 500000])
        planned_qty = batch_size
        actual_qty = int(planned_qty * random.uniform(0.90, 1.02)) if status == "Completed" else None
        reject_qty = int(actual_qty * random.uniform(0.005, 0.05)) if actual_qty else 0

        # OEE metrics for completed orders
        if status == "Completed":
            avail = round(random.uniform(75, 98), 2)
            perf = round(random.uniform(80, 99), 2)
            qual = round(random.uniform(92, 99.9), 2)
            oee = round(avail * perf * qual / 10000, 2)
        else:
            avail = perf = qual = oee = None

        priority = random.choices(["High", "Medium", "Low"], weights=[15, 60, 25])[0]

        rows.append((
            f"WO-{i+1:06d}", prod[0], product_code, batch_size, "units",
            planned_start, actual_start, planned_end, actual_end,
            line, area, priority, status,
            avail, perf, qual, oee,
            planned_qty, actual_qty, reject_qty,
            random.choice(schedulers), None,
        ))

    for i in range(0, len(rows), 1000):
        cursor.executemany("""
            INSERT INTO dbo.MESProductionOrders (
                WorkOrderNumber, ProductName, ProductCode, BatchSize, UnitOfMeasure,
                PlannedStartDate, ActualStartDate, PlannedEndDate, ActualEndDate,
                ProductionLine, Area, Priority, Status,
                OEE_Availability, OEE_Performance, OEE_Quality, OEE_Overall,
                PlannedQuantity, ActualQuantity, RejectQuantity,
                ScheduledBy, Notes
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, rows[i:i+1000])
    print(f"    Inserted {len(rows)} production orders")


def generate_mes_equipment_logs(conn):
    """Generate ~15,000 equipment state logs."""
    print("  Generating MESEquipmentLogs...")
    cursor = conn.cursor()

    start_date = datetime(2023, 6, 1)
    end_date = datetime(2025, 12, 31)

    rows = []
    for equip_id, equip_name, equip_type in MES_EQUIPMENT:
        line = random.choice(PRODUCTION_LINES)
        current_time = start_date

        while current_time < end_date and len(rows) < 16000:
            state = random.choices(EQUIP_STATES, weights=EQUIP_STATE_WEIGHTS)[0]

            duration_map = {
                "Running": (30, 480), "Idle": (10, 120), "Maintenance": (60, 480),
                "Changeover": (30, 180), "Cleaning": (30, 120), "Breakdown": (15, 360),
            }
            d_low, d_high = duration_map[state]
            duration = random.randint(d_low, d_high)
            end_time = current_time + timedelta(minutes=duration)

            wo = f"WO-{random.randint(1,3000):06d}" if state == "Running" else None

            rows.append((
                equip_id, equip_name, equip_type, line,
                state, current_time, end_time, duration,
                random.choice(OPERATORS) if state in ("Running", "Changeover", "Cleaning") else None,
                wo, None,
            ))

            current_time = end_time + timedelta(minutes=random.randint(5, 30))

    random.shuffle(rows)
    rows = rows[:15000]

    for i in range(0, len(rows), 1000):
        cursor.executemany("""
            INSERT INTO dbo.MESEquipmentLogs (
                EquipmentID, EquipmentName, EquipmentType, ProductionLine,
                State, StartTime, EndTime, DurationMinutes,
                OperatorID, WorkOrderNumber, Notes
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, rows[i:i+1000])
    print(f"    Inserted {len(rows)} equipment log records")


def generate_mes_downtime(conn):
    """Generate ~5,000 downtime events."""
    print("  Generating MESDowntimeEvents...")
    cursor = conn.cursor()

    start_date = datetime(2023, 6, 1)
    end_date = datetime(2025, 12, 31)

    corrective_actions = [
        "Part replaced and calibrated", "Rewired and tested",
        "Material reordered from alternate supplier", "Operator retrained",
        "Preventive maintenance schedule updated", "Root cause analysis completed",
        "Process parameters adjusted", "Equipment cleaned and verified",
        "Spare part inventory updated", "SOP revised and distributed",
    ]

    rows = []
    for _ in range(5000):
        equip = random.choice(MES_EQUIPMENT)
        line = random.choice(PRODUCTION_LINES)
        reason_cat = random.choices(
            list(DOWNTIME_REASONS.keys()),
            weights=[20, 15, 10, 20, 15, 12, 8],
        )[0]
        reason = random.choice(DOWNTIME_REASONS[reason_cat])
        category = "Planned" if reason_cat in ("Scheduled Maintenance", "Changeover") else "Unplanned"

        dt_start = rand_date(start_date, end_date)
        duration = random.randint(5, 480)
        dt_end = dt_start + timedelta(minutes=duration)

        impact = "Critical" if duration > 240 else "Major" if duration > 60 else "Minor"

        rows.append((
            equip[0], equip[1], line,
            dt_start, dt_end, duration,
            category, reason, reason_cat, impact,
            f"Root cause: {reason.lower()}" if random.random() > 0.3 else None,
            random.choice(corrective_actions) if random.random() > 0.2 else None,
            random.choice(OPERATORS),
        ))

    for i in range(0, len(rows), 1000):
        cursor.executemany("""
            INSERT INTO dbo.MESDowntimeEvents (
                EquipmentID, EquipmentName, ProductionLine,
                StartTime, EndTime, DurationMinutes,
                Category, Reason, ReasonCategory, Impact,
                RootCause, CorrectiveAction, ReportedBy
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, rows[i:i+1000])
    print(f"    Inserted {len(rows)} downtime event records")


def generate_cip_cycles(conn):
    """Generate ~4,000 CIP cycles with ~5 steps each (~20K step rows)."""
    print("  Generating CIPCycles + CIPStepDetails...")
    cursor = conn.cursor()

    start_date = datetime(2023, 1, 1)
    end_date = datetime(2025, 12, 31)
    verifiers = ["QA-Smith", "QA-Johnson", "QA-Williams", "QA-Brown", "QA-Garcia", "QA-Davis"]

    cycle_rows = []
    step_rows = []

    for i in range(4000):
        equip = random.choice(CIP_EQUIPMENT)
        recipe = random.choice(CIP_RECIPES)
        cycle_num = f"CIP-{i+1:06d}"

        cycle_start = rand_date(start_date, end_date)

        # Determine steps based on recipe
        if recipe == "Sanitize Only":
            step_defs = [CIP_STEPS[0], CIP_STEPS[5]]  # Pre-Rinse + Sanitize
        elif recipe == "Allergen CIP":
            step_defs = list(CIP_STEPS)  # All steps
        elif recipe == "Heavy Soil CIP":
            step_defs = list(CIP_STEPS)  # All steps, longer durations
        else:
            # Standard or API Changeover — skip acid wash sometimes
            if random.random() > 0.6:
                step_defs = [CIP_STEPS[0], CIP_STEPS[1], CIP_STEPS[2], CIP_STEPS[4], CIP_STEPS[5]]
            else:
                step_defs = list(CIP_STEPS)

        step_time = cycle_start
        total_duration = 0
        is_failed = random.random() < 0.04  # 4% failure rate
        fail_step = random.randint(0, len(step_defs)-1) if is_failed else -1

        for seq, (s_name, s_chem, s_conc, s_temp, s_flow, s_dur) in enumerate(step_defs):
            # Adjust for heavy soil
            if recipe == "Heavy Soil CIP":
                s_dur = int(s_dur * 1.5)

            actual_dur = s_dur + random.randint(-30, 60)
            if actual_dur < 30:
                actual_dur = 30

            actual_temp = round(s_temp + random.uniform(-3, 3), 1)
            actual_flow = round(s_flow + random.uniform(-15, 15), 1)

            conductivity = None
            if "Rinse" in s_name or s_name == "Sanitize":
                if is_failed and seq == fail_step:
                    conductivity = round(random.uniform(1.5, 5.0), 2)  # Out of spec
                else:
                    conductivity = round(random.uniform(0.05, 0.95), 2)

            step_status = "Failed" if (is_failed and seq == fail_step) else "Completed"
            end_step = step_time + timedelta(seconds=actual_dur)

            step_rows.append((
                i + 1,  # placeholder CycleID — will be actual after cycle insert
                cycle_num, seq + 1, s_name, s_chem,
                s_conc if s_conc > 0 else None,
                s_temp, actual_temp, actual_flow, s_flow,
                actual_dur, s_dur, conductivity,
                step_status,
                random.randint(1, 5) if s_name in ("Caustic Wash", "Acid Wash") else 1,
            ))

            total_duration += actual_dur
            step_time = end_step + timedelta(seconds=random.randint(10, 60))

        cycle_end = cycle_start + timedelta(seconds=total_duration + len(step_defs) * 30)

        # Final quality metrics
        if is_failed:
            final_cond = round(random.uniform(1.5, 8.0), 2)
            final_toc = round(random.uniform(55, 200), 2)
            result = "Fail"
        else:
            final_cond = round(random.uniform(0.05, 0.90), 2)
            final_toc = round(random.uniform(5, 45), 2)
            result = "Pass"

        final_ph = round(random.uniform(6.5, 7.5), 2)
        product_before = random.choice(CIP_PRODUCTS)
        product_after = random.choice([p for p in CIP_PRODUCTS if p != product_before])

        cycle_rows.append((
            cycle_num, equip[0], equip[1], equip[2], recipe,
            cycle_start, cycle_end, total_duration // 60,
            result, final_cond, final_toc, final_ph,
            1.30, 50.00,
            random.choice(OPERATORS),
            random.choice(verifiers) if result == "Pass" else None,
            product_before, product_after, None,
        ))

    # Insert cycles
    for i in range(0, len(cycle_rows), 1000):
        cursor.executemany("""
            INSERT INTO dbo.CIPCycles (
                CycleNumber, EquipmentID, EquipmentName, EquipmentType, RecipeName,
                StartTime, EndTime, TotalDurationMinutes,
                Result, FinalConductivity, FinalTOC, FinalpH,
                ConductivityLimit, TOCLimit,
                OperatorID, VerifiedBy, ProductBefore, ProductAfter, Notes
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, cycle_rows[i:i+1000])

    # Now get the actual CycleIDs
    cursor.execute("SELECT CycleID, CycleNumber FROM dbo.CIPCycles ORDER BY CycleID")
    cycle_id_map = {row[1]: row[0] for row in cursor.fetchall()}

    # Fix step_rows to use actual CycleIDs
    fixed_steps = []
    for row in step_rows:
        cycle_num = row[1]
        actual_id = cycle_id_map.get(cycle_num, row[0])
        fixed_steps.append((actual_id,) + row[1:])

    for i in range(0, len(fixed_steps), 1000):
        cursor.executemany("""
            INSERT INTO dbo.CIPStepDetails (
                CycleID, CycleNumber, StepSequence, StepName, ChemicalUsed,
                ChemicalConcentration, SetpointTemp, ActualTemp,
                FlowRate, SetpointFlowRate, DurationSeconds, SetpointDuration,
                Conductivity, Status, Recirculations
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, fixed_steps[i:i+1000])

    print(f"    Inserted {len(cycle_rows)} CIP cycles + {len(fixed_steps)} step details")


def grant_permissions(conn):
    """Grant SELECT on new tables to the readonly user."""
    print("  Granting permissions to ai_readonly...")
    cursor = conn.cursor()
    user = os.getenv("DB_USER", "ai_readonly")
    tables = [
        "BatchProcessSteps", "MESProductionOrders", "MESEquipmentLogs",
        "MESDowntimeEvents", "CIPCycles", "CIPStepDetails",
    ]
    for tbl in tables:
        try:
            cursor.execute(f"GRANT SELECT ON dbo.{tbl} TO [{user}]")
            print(f"    GRANT SELECT on {tbl} -> {user}")
        except Exception as e:
            print(f"    Warning: Could not grant on {tbl}: {e}")


# ── Main ───────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  Phase 2 Database Setup")
    print("=" * 60)

    print("\n[1/8] Connecting to database...")
    conn = get_admin_conn()
    print("  Connected.")

    print("\n[2/8] Creating tables...")
    cursor = conn.cursor()
    for ddl in DDL_STATEMENTS:
        for stmt in ddl.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                try:
                    cursor.execute(stmt)
                except Exception as e:
                    print(f"  Warning: {e}")
    print("  Tables created.")

    print("\n[3/8] Adding more batch records...")
    generate_extra_batches(conn)

    print("\n[4/8] Generating batch process steps...")
    generate_batch_process_steps(conn)

    print("\n[5/8] Generating MES production orders...")
    generate_mes_production_orders(conn)

    print("\n[6/8] Generating MES equipment logs...")
    generate_mes_equipment_logs(conn)

    print("\n[7/8] Generating MES downtime events...")
    generate_mes_downtime(conn)

    print("\n[8/8] Generating CIP cycles + step details...")
    generate_cip_cycles(conn)

    print("\n[+] Granting permissions...")
    grant_permissions(conn)

    # Print summary
    print("\n" + "=" * 60)
    print("  Summary")
    print("=" * 60)
    cursor = conn.cursor()
    for tbl in ["PharmaBatches", "BatchProcessSteps", "MESProductionOrders",
                "MESEquipmentLogs", "MESDowntimeEvents", "CIPCycles", "CIPStepDetails"]:
        cursor.execute(f"SELECT COUNT(*) FROM dbo.{tbl}")
        count = cursor.fetchone()[0]
        print(f"  {tbl:30s}  {count:>8,} rows")

    conn.close()
    print("\nDone! Phase 2 data is ready.")


if __name__ == "__main__":
    main()
