import unittest,hashlib,base64,io,urllib.error
from unittest.mock import patch
from Engine.integration import visual_question_engine as v
from Engine.integration.visual_template_assets import TEMPLATES
class VisualTests(unittest.TestCase):
    def test_templates(self):
        for pid,e in TEMPLATES.items():
            t=dict(possibility_id=pid,difficulty=e['level'],givens=e['givens'],unknown=e['unknown'],reasoning_steps=e['steps'],concept_id='c',qp_id='q',archetype_ids=['a'])
            q=v.candidate(t,e['subject'])
            self.assertEqual(q['answer'],q['option_'+q['correct_option'].lower()])
            self.assertEqual(len(set(q['option_'+x] for x in 'abcd')),4)
            self.assertEqual(q['catalog_possibility_id'],pid)
            self.assertIn(e['transcript'],v.review_payload(q)['question_text'])
            self.assertEqual(hashlib.sha256(base64.b64decode(e['png'])).hexdigest(),e['sha256'])
            with self.assertRaises(ValueError):v.candidate({**t,'unknown':'changed'},e['subject'])
            with self.assertRaises(ValueError):v.candidate(t,'wrong subject')
            with patch.object(v,'validate_bucket'),patch.object(v.bio,'_request',side_effect=[b'{}',base64.b64decode(e['png'])]) as r:
                self.assertTrue(v.upload('https://example.invalid','secret',pid).endswith(e['path']))
                self.assertEqual(r.call_args.kwargs,{'auth':False})
            with patch.object(v,'validate_bucket'),patch.object(v.bio,'_request',side_effect=[urllib.error.HTTPError('url',409,'existing',{},io.BytesIO()),b'wrong']):
                with self.assertRaises(RuntimeError):v.upload('https://example.invalid','secret',pid)
    def test_legacy_and_unregistered(self):
        self.assertIsNone(v.candidate({'possibility_id':'unregistered'},'maths'))
        self.assertEqual(v.save_rpc(v.bio.TARGET),'rpc/save_biology_visual_question_atomic')
        self.assertTrue(v.registered({'possibility_id':v.bio.TARGET}))
        q=v.candidate({'possibility_id':v.bio.TARGET,'concept_id':'c','qp_id':'p','archetype_ids':['a']},'biology')
        self.assertEqual(v.marker(q),v.bio.TARGET)
    def test_known_answers(self):
        import math
        self.assertEqual(round(200*math.log(2)),139)
        self.assertEqual(max((9*1,2*5,1*20)),20)
        self.assertEqual(TEMPLATES['U1_CH4_ST3_C4_P1_A1_P1']['options'][1],'Diagram II')
if __name__=='__main__':unittest.main()
