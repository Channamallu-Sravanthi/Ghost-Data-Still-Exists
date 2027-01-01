"""Three challenge-oriented custom checks plus whole-file schema validation."""
import csv, json, tempfile, unittest
from pathlib import Path
import sys
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'code'))
from main import make_outputs
DATASET=ROOT/'dataset'  # set up by the challenge runner; not packaged
OUTPUT=ROOT/'output.csv'

class GhostDataChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not DATASET.exists():
            raise unittest.SkipTest('Place the supplied dataset in ./dataset before running these tests')
        with OUTPUT.open(newline='',encoding='utf-8') as f:
            cls.rows=list(csv.DictReader(f))
        cls.by_id={r['case_id']:r for r in cls.rows}

    def test_01_full_schema_and_sort_order(self):
        self.assertEqual(len(self.rows),518)
        self.assertEqual(list(self.rows[0].keys()),['case_id','deletion_status','steps_json'])
        nums=[int(r['case_id'].split('_')[1]) for r in self.rows]
        self.assertEqual(nums,sorted(nums))
        for row in self.rows:
            self.assertIn(row['deletion_status'],{'COMPLETE','INCOMPLETE','NOT_APPLICABLE'})
            steps=json.loads(row['steps_json'])
            for i,s in enumerate(steps,1):
                self.assertEqual(s['step_no'],i)
                self.assertEqual(set(s),{'step_no','phase','system_id','resource_id','operation','state','evidence_id'})

    def test_02_unmatched_subject_is_not_applicable(self):
        # Custom case: no identity, evidence, or activity link for this synthetic email.
        with tempfile.TemporaryDirectory() as tmp:
            req=Path(tmp)/'requests.csv'; out=Path(tmp)/'out.csv'
            with req.open('w',newline='',encoding='utf-8') as f:
                w=csv.DictWriter(f,fieldnames=['case_id','email','requested_at','reported_status','reported_at','audit_at','request_text'])
                w.writeheader(); w.writerow({'case_id':'case_9999','email':'synthetic.no.match@example.invalid','requested_at':'2026-10-01T00:00:00Z','reported_status':'COMPLETE','reported_at':'2026-10-01T01:00:00Z','audit_at':'2026-10-02T00:00:00Z','request_text':'Delete my account'})
            # Avoid reparsing all evidence artifacts for this isolated no-match case.
            with patch('main.collect_evidence', return_value=([], [])):
                generated,_=make_outputs(DATASET,out,None,req)
            self.assertEqual(generated[0]['deletion_status'],'NOT_APPLICABLE')
            self.assertEqual(json.loads(generated[0]['steps_json']),[])

    def test_03_residual_data_produces_remediation_plan(self):
        # Select a generated row that has a finding and verify recommendations are not falsely evidenced.
        chosen=None
        for row in self.rows:
            steps=json.loads(row['steps_json'])
            if any(s['phase']=='FINDING' for s in steps) and any(s['phase']=='REMEDIATION' for s in steps):
                chosen=steps; break
        self.assertIsNotNone(chosen,'Expected at least one residual-data case')
        remediation=[s for s in chosen if s['phase']=='REMEDIATION']
        self.assertTrue(remediation)
        self.assertTrue(all(s['evidence_id']=='' for s in remediation))
        self.assertTrue(all(s['operation'] not in {'DELETE_RECORD','REDACT_RECORD','ANONYMIZE_RECORD','BLOCK_RESTORE','DISABLE_DATA_FLOW'} or s['state'] for s in remediation))

    def test_04_retained_security_records_are_not_deleted(self):
        # Custom policy check: security audit records must be represented as retained/present, never DELETE_RECORD.
        steps=[s for r in self.rows for s in json.loads(r['steps_json']) if s['system_id']=='security_service']
        self.assertTrue(steps,'Expected security-service verification steps in the dataset')
        self.assertTrue(all(s['operation']!='DELETE_RECORD' for s in steps))

if __name__=='__main__': unittest.main(verbosity=2)
