import sys
import os
import datetime


def forall(seq,cond):
    """True if cond(x) holds for all x in seq, otherwise False."""
    for x in seq:
        if not cond(x): return False
    return True

def find_if(cond,seq):
    """
    Return the first x in seq such that cond(x) holds, if there is one.
    Otherwise return None.
    """
    for x in seq:
        if cond(x): return x
    return None

def is_done(b1,state,goal, done_state):
    if b1 == done_state: return True
    if b1 in goal.pos and goal.pos[b1] != state.pos[b1]:
        return False
    if state.pos[b1] == done_state: return True
    return is_done(state.pos[b1],state,goal,done_state)

def all(state):
    return state.clear.keys()

def print_state(state,indent=4):
    """Print each variable in state, indented by indent spaces."""
    if state != False:
        for (name,val) in vars(state).items():
            if name != '__name__':
                for x in range(indent): sys.stdout.write(' ')
                sys.stdout.write(state.__name__ + '.' + name)
                print(' =', val)
    else: print('False')

print_goal = print_state

def print_operators(olist):
    """Print out the names of the operators"""
    print('OPERATORS:', ', '.join(olist))

def print_methods(mlist):
    """Print out a table of what the methods are for each task"""
    print('{:<14}{}'.format('TASK:','METHODS:'))
    for task in mlist:
        print('{:<14}'.format(task) + ', '.join(
            [f.__name__ for f in mlist[task]]))

def get_finished_time(results):
    max_finish_time = 0
    for item in results:
        if item[-1] > max_finish_time:
            max_finish_time = item[-1]
    print("max_finish_time: ", max_finish_time)
    return max_finish_time

def record_result(format_result, time_cost, resource_list, max_finish_time, output_dir=None):
    current_datetime_str = datetime.datetime.now().strftime("%m%d_%H_%M_%S")
    file_name = "result_" + current_datetime_str + ".txt"
    # 如果指定了输出目录,则在该目录下创建文件
    if output_dir:
        file_name = os.path.join(output_dir, file_name)
    with open(file_name, mode='w', encoding='utf-8') as output_file:
        output_file.write("** Timecost: " + str(time_cost) + "\n")
        output_file.write("** Makespan: " + str(max_finish_time) + "\n")
        for res_item in resource_list:
            output_file.write("** {0} - Resource Timeline: ".format(res_item.resource_id) + str(res_item.quantity_timeline) + "\n")
        output_file.write("** 规划结果 **\n")
        for plan_t in format_result:
            plan= str(plan_t)
            output_file.write(plan)
            output_file.write("\n")