import unittest
from worker import *
class Tests(unittest.TestCase):
 def test_clean(self):
    vals,_,amb,_=extract('<title>Exam 2027</title><table><tr><td>Registration closes</td><td>23 March 2027</td></tr></table>',2027)
    self.assertFalse(amb); self.assertEqual(classify({},vals,amb),('updated',{'registration_close':'2027-03-23'}))
 def test_conflict(self):
    self.assertEqual(classify({'registration_close':'2027-03-20'},{'registration_close':'2027-03-23'},False),('review',{}))
 def test_ambiguous(self):
    for row in ['Registration closes 23 March 2027 (tentative)','Registration closes 23–25 March 2027','Registration closes 23 March 2025']:
      v,_,a,_=extract('<title>Exam 2027</title><p>'+row+'</p>',2027)
      self.assertEqual(classify({},v,a)[0],'review')
 def test_wrong_year(self):
    v,_,a,_=extract('<title>Exam 2026</title><p>Registration closes 23 March 2027</p>',2027)
    self.assertTrue(a)
 def test_order(self):
    self.assertEqual(classify({'registration_open':'2027-04-01'},{'registration_close':'2027-03-23'},False)[0],'review')
 def test_hosts(self):
    for u in ['https://neet.nta.nic.in.evil.com','http://neet.nta.nic.in','https://neet.nta.nic.in@evil.com']:
      self.assertFalse(allowed(u))
    self.assertTrue(allowed('https://neet.nta.nic.in/'))
 def test_empty(self):
    self.assertEqual(classify({}, {},False)[0],'review')
 def test_verified(self):
    self.assertEqual(classify({'exam_start':'2027-05-01'},{'exam_start':'2027-05-01'},False)[0],'verified')
if __name__=='__main__': unittest.main()
