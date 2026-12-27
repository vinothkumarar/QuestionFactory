import unittest,base64,hashlib
from Engine.integration import visual_question_engine as v
from Engine.integration.biology_neet_visual_assets import NEET_VISUALS
class NeetVisualTests(unittest.TestCase):
 def test_assets(self):
  self.assertEqual(len(NEET_VISUALS),2)
  for pid,e in NEET_VISUALS.items():
   data=base64.b64decode(e['png'],validate=True)
   self.assertEqual(data[:8],b'\x89PNG\r\n\x1a\n')
   self.assertEqual(hashlib.sha256(data).hexdigest(),e['sha256'])
   t=dict(possibility_id=pid,difficulty=e['level'],givens=e['givens'],unknown=e['unknown'],reasoning_steps=e['steps'],concept_id='c',qp_id='p',archetype_ids=['a'])
   self.assertTrue(v.registered(t))
   q=v.candidate(t,'Biology')
   self.assertEqual(q['answer'],q['option_'+q['correct_option'].lower()])
   self.assertEqual(len(set(q['option_'+k] for k in 'abcd')),4)
   self.assertIn(e['transcript'],v.review_payload(q)['question_text'])
   self.assertEqual(v.save_rpc(pid),'rpc/save_registered_visual_question_atomic')
   with self.assertRaises(ValueError):v.candidate(t,'Chemistry')
   with self.assertRaises(ValueError):v.candidate(dict(t,unknown='incorrect'),'Biology')
 def test_preservation(self):
  from Engine.integration.visual_template_assets import TEMPLATES
  for pid,e in TEMPLATES.items():self.assertEqual(v.TEMPLATES[pid],e)
if __name__=='__main__':unittest.main()
