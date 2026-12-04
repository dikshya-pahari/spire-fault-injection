#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <time.h>
#include "spu_alarm.h"
#include "fault_injection.h"
#include "signature.h"
#include "data_structs.h"

extern server_data_struct DATA;
extern server_variables   VAR;
extern network_variables  NET;
extern benchmark_struct   BENCH;
extern int Use_FI;
int count = 0;

const char* packet_type_names[] = {"DUMMY", 
		   "PO_REQUEST", "PO_ACK", "PO_ARU", "PROOF_MATRIX",
		   "PRE_PREPARE", "PREPARE", "COMMIT", "RECON",
           "TAT_MEASURE", "RTT_PING", "RTT_PONG", "RTT_MEASURE", "TAT_UB",
           "NEW_LEADER", "NEW_LEADER_PROOF",
           "RB_INIT", "RB_ECHO", "RB_READY",
           "REPORT", "PC_SET", "VC_LIST", "VC_PARTIAL_SIG", "VC_PROOF",
           "REPLAY", "REPLAY_PREPARE", "REPLAY_COMMIT",
           "ORD_CERT", "PO_CERT", "CATCHUP_REQUEST", "JUMP",
           "NEW_INCARNATION", "INCARNATION_ACK", "INCARNATION_CERT",
           "PENDING_STATE", "PENDING_SHARE",
           "RESET_VOTE", "RESET_SHARE",
           "RESET_PROPOSAL", "RESET_PREPARE", "RESET_COMMIT",
           "RESET_NEWLEADER", "RESET_NEWLEADERPROOF", 
           "RESET_VIEWCHANGE", "RESET_NEWVIEW", "RESET_CERT",
		   "UPDATE", "CLIENT_RESPONSE", 
           "OOB_CONFIG", "IB_CONFIG,MAX_MESS_TYPE"};

/* Selection policy for the targeted (field) mutations.
 *   FI=1 : deterministic -- mutate when the sequence number is a multiple of 10 (Aren's original rule)
 *   FI=3 : random        -- mutate with probability 1/20, the same rule Narek's FI=2 uses
 * The manipulation itself (which fields, what value) is identical for FI=1 and FI=3,
 * so comparing them isolates the effect of HOW messages are selected. */
static int FI_Select(int32u seq_num)
{
    if (Use_FI == 1)
        return (seq_num % 10 == 0);
    else /* Use_FI == 3 */
        return (rand() % 20 == 1);
}

/* Move Aren's test cases to one place in prime for ease of use.
* Just run a switch statement across all the relevant packet types,
* letting us add more later more conveniently. */
signed_message *FAULT_INJECTION_Manipulate_Message (signed_message *message)
{
    //printf("Current FI Value at Signature %d\n", Use_FI);
    if(Use_FI == 1 || Use_FI == 3)
    {
        switch ((enum packet_types) message->type)
        {
            case PO_ACK:
            {
                //Aren Test 1
                po_ack_message *po_ack_specific = (po_ack_message*)(message + 1);
                po_ack_part *ack_part = (po_ack_part *)(po_ack_specific + 1);
                int32u old_seq, old_inc;
                for(int i = 0; i < po_ack_specific->num_ack_parts; i++)
                {
                    if (VAR.My_Server_ID == 1 && FI_Select(ack_part->seq.seq_num)) {
                        old_seq = ack_part->seq.seq_num;
                        old_inc = ack_part->seq.incarnation;
                        ack_part->seq.seq_num = rand();
                        ack_part->seq.incarnation = rand();
                        Alarm(PRINT, "FI%d: PO_ACK part %d (originator %u): seq %u -> %u, incarnation %u -> %u\n",
                              Use_FI, i, ack_part->originator, old_seq, ack_part->seq.seq_num,
                              old_inc, ack_part->seq.incarnation);
                    }
                    /* FIX (confirmed by Prof. Babay): advance to the next ack part on EVERY
                     * iteration. Previously this line was inside the if, so the loop kept
                     * re-checking the first part and never reached the others. */
                    ack_part = (po_ack_part *)(ack_part + 1);
                }
                // small change ToDo change -->> ps.seq_num--; ps.seq_num;
                break;
            }

            case PRE_PREPARE:
            {
                pre_prepare_message *pp_specific = (pre_prepare_message *)(message + 1);
                if (VAR.My_Server_ID == 1 && FI_Select(pp_specific->seq_num)) {
                    int32u old_pp = pp_specific->seq_num;
                    pp_specific->seq_num = rand();
                    Alarm(PRINT, "FI%d: PRE_PREPARE seq %u -> %u\n", Use_FI, old_pp, pp_specific->seq_num);
                }
                break;
            }

            default:
            break;
        }
    }
    else if(Use_FI == 2)
    {
	count++;
	if(rand() % 20 != 1)
		return message;

        unsigned int offset = rand() % message->len;
        char rand_val = rand() % 256;
        // signed message header size is 160, increment offset past this to prevent rampant segfaults
        char *offset_pointer = ((char *) message) + offset + 160;

        char base_val = *offset_pointer;
        *offset_pointer = rand_val;

        /* Not really sure how to log these changes uniquely here,
         * using type + len for now, but not if sure that 
         * guarantees a unique marker for each packet. */
        Alarm(PRINT, "Count: %d - Type: %s - Len: %d - Modified Byte: %d from %d to %d.\n", 
                count, packet_type_names[message->type], message->len, offset, base_val, rand_val);
    }

    return message;
}