"""Human-authored task proposals for existing PDFs; no captured model outputs."""
from phase2_expected import expected


def with_tasks(number):
    result=expected(number)
    result['tasks']=[{'local_id':f't{index+1}','title':item['action'], 'obligation_id':item['local_id'],
                     'depends_on':['t1'] if number==4 and index==1 else [],'priority':'medium'}
                    for index,item in enumerate(result['obligations'])]
    return result
