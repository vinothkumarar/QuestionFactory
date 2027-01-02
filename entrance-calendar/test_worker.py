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

from unittest.mock import patch
class V11Tests(unittest.TestCase):
 def test_vit_adjacent_date_first(self):
    h='<title>VITEEE 2027</title><h5>October 20<sup>th</sup>, 2026</h5><p>Issue of Online Application</p><h5>March 31<sup>st</sup>, 2027</h5><p>Last Date for Online Application</p>'
    v,_,a,_=extract(h,2027,'VITEEE')
    self.assertFalse(a); self.assertEqual(v,{'registration_open':'2026-10-20','registration_close':'2027-03-31'})
 def test_nested_table(self):
    h='<title>NEET UG 2027</title><table><tr><td><p>Last date for submission of online form</p></td><td><div>31/03/2027</div></td></tr></table>'
    v,_,a,_=extract(h,2027,'NEET_UG')
    self.assertFalse(a); self.assertEqual(v['registration_close'],'2027-03-31')
 def test_aeee(self):
    v,_,a,_=extract('<title>AEEE 2027</title><p>Applications for B.Tech 2027 opened on November 7, 2026.</p><p>AEEE 2027 will be conducted between April 15th and May 7th 2027.</p>',2027,'AEEE')
    self.assertFalse(a); self.assertEqual(v,{'registration_open':'2026-11-07','exam_start':'2027-04-15','exam_end':'2027-05-07'})
 def test_bits_sessions_review(self):
    v,_,a,_=extract('<title>BITSAT 2027</title><p>23-MAR-2027</p><h3>Deadline to apply online for BITSAT-2027 for Session-1 or Both the sessions</h3>',2027,'BITSAT')
    self.assertEqual(v.get('registration_close'),'2027-03-23'); self.assertTrue(a)
 def test_unrelated_source(self):
    self.assertFalse(allowed('https://vit.ac.in','NEET_UG'))
 def test_notice_link_filter(self):
    p=page_parse('<a href="/2026/NEET-notice.pdf">NEET 2026 notice</a><a href="/NEET-2027.pdf">NEET 2027 notice</a><a href="https://vit.ac.in/VITEEE-2027.pdf">VITEEE</a>')
    self.assertEqual(notice_links(p,'https://neet.nta.nic.in/',{'exam_year':2027,'exam_code':'NEET_UG'}),['https://neet.nta.nic.in/NEET-2027.pdf'])
 def test_pdf_rows(self):
    # Minimal original one-page PDF fixture, no third-party material.
    content=b'BT /F1 12 Tf 50 700 Td (NEET UG 2027) Tj 0 -20 Td (Registration closes 31 March 2027) Tj ET'
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',b'<< /Length '+str(len(content)).encode()+b' >>\nstream\n'+content+b'\nendstream']
    data=b'%PDF-1.4\n'; offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(data)); data+=str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
    start=len(data); data+=b'xref\n0 6\n0000000000 65535 f \n'+b''.join(f'{x:010d} 00000 n \n'.encode() for x in offsets[1:])+b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n'+str(start).encode()+b'\n%%EOF'
    v,_,a=extract_rows(pdf_rows(data),'',2027,'NEET_UG')
    self.assertFalse(a); self.assertEqual(v['registration_close'],'2027-03-31')
 def test_cache_and_pdf_change(self):
    row={'exam_code':'NEET_UG','exam_year':2027,'source_url':'https://neet.nta.nic.in/','official_url':'https://neet.nta.nic.in/'}
    html=b'<title>NEET UG 2027</title><p>Registration closes 31 March 2027</p>'
    with patch('worker.get',return_value=(html,row['source_url'],'text/html','utf-8')):
        status,changes,digest,source,vals,evidence,links=inspect(row)
        self.assertEqual(status,'updated')
        with patch('worker.extract',side_effect=AssertionError('should use cache')):
            cached=inspect(row,{'status':status,'source_hash':digest,'candidate':vals,'evidence':evidence})
            self.assertEqual(cached[0],'updated')
 def test_fail_isolated(self):
    row={'exam_code':'NEET_UG','exam_year':2027,'source_url':'https://neet.nta.nic.in/','official_url':'https://neet.nta.nic.in/'}
    with patch('worker.get',side_effect=ValueError('HTTP 503')):
        result=inspect(row)
        self.assertEqual(result[0],'error'); self.assertIn('HTTP 503',result[5][0])
if __name__=='__main__': unittest.main()
