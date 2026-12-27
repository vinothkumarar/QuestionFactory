import unittest,json
from types import SimpleNamespace
from Engine.integration.independent_answer_review import verify_questions
from Engine.integration.biology_neet_profile import biology_neet_context
class ReviewTest(unittest.TestCase):
 def call(self,subject,answer,verdict="pass",**kw):
  seen=[]
  def create(**args):
   seen.append(args["input"])
   return SimpleNamespace(output_text=json.dumps([dict(verdict=verdict,computed_answer=answer,reason="independently solved")]))
  c=SimpleNamespace(responses=SimpleNamespace(create=create))
  q=dict(question_text="Identify the viroid.",option_a="Naked RNA",option_b="DNA bacterium",option_c="Protein only",option_d="Fungus",correct_option="A",answer="Naked RNA",explanation="Viroids lack a capsid.")
  verify_questions(c,[q],subject,"Biological Classification","Viruses and Viroids",**kw)
  return seen[0]
 def test_biology(self):
  text=self.call("Biology","A",subtopic_code="B1_CH2_ST3",difficulty="S1")
  self.assertIn("viroid naked RNA",text);self.assertIn("Assigned difficulty: S1",text)
  with self.assertRaisesRegex(RuntimeError,"option mismatch"):self.call("Biology","B")
  with self.assertRaisesRegex(RuntimeError,"option mismatch"):self.call("Biology","Naked RNA")
  with self.assertRaisesRegex(RuntimeError,"rejected"):self.call("Biology","A","fail")
 def test_other_subjects(self):
  for s in ["Maths","Physics","Chemistry"]:
   text=self.call(s,"original computed answer")
   self.assertNotIn("QUALITY GATE v4",text)
 def test_anchors(self):
  self.assertIn("Gramineae",biology_neet_context("B2_CH1_ST7"));self.assertIn("B6_CH1",biology_neet_context("B1_CH3_ST5"));self.assertIn("typical",biology_neet_context("B2_CH2_ST2").lower())
if __name__=="__main__":unittest.main()
